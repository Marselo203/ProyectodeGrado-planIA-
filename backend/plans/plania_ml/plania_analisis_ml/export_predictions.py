# plans/plania_ml/plania_analisis_ml/export_predictions.py

import os
import uuid
import hashlib
from datetime import datetime
import re  # <-- Añadir import

from PIL import Image
import numpy as np
import torch
from xml.dom.minidom import Document

from django.db import transaction
from django.contrib.gis.geos import Polygon, LineString

from plans.models import (
    Project,
    Asset,
    Plan,
    Space,
    Detection,
    Category,
)
# === MODIFICADO: Importar el mapa de colores ===
from plans.plania_ml.plania_analisis_ml.EJEMPLO import (
    FloorplanPostprocessor, 
    COLOR_MAP_ES, 
    CPOOL_ROOMS, 
    ICON_ID_WINDOW, 
    ICON_ID_DOOR
)
from plans.plania_ml.plania_analisis_ml.segmentation_to_svg import (
    segmentation_to_svg,
    create_svg_legend,
)
from plans.plania_ml.plania_analisis_ml.polygons_to_svg import (
    create_polygon_svg,
    create_detailed_svg,
)

# ✅ Para rasterizar las geometrías a máscaras
from plans.plania_ml.plania_analisis_ml.floortrans.plotting import polygons_to_image
from plans.plania_ml.plania_analisis_ml.floortrans.post_prosessing import split_prediction, get_polygons
from scipy.ndimage import label as cc_label

try:
    from plania_analisis_ml.exports.svg_mapping import CLASS_ID_2_SVG
except Exception:
    # Fallback mínimo (ajústalo a tus IDs reales si difieren)
    CLASS_ID_2_SVG = {
        1: ('Space', 'Outdoor'),
        2: ('Wall',  'External'),
        3: ('Space', 'Kitchen'),
        4: ('Space', 'LivingRoom'),
        5: ('Space', 'Bedroom'),
        6: ('Space', 'Bath'),
        7: ('Space', 'Entry'),
        8: ('Railing', 'Railing'),
        9: ('Space', 'Storage'),
        10: ('Space', 'Garage'),
        11: ('Space', 'Undefined'),
        100: ('Door',   'Swing'),
        101: ('Window', 'Regular'),
    }

# ============================================================
# Helpers de inferencia
# ============================================================

def _basic_load_image_as_tensor(path, device):
    """
    Fallback: abre una imagen y la convierte en tensor [1,3,H,W] float32 0-1.
    Esto sirve si tu postprocessor no tiene preprocess_single_image() ni
    predict_from_path().
    """
    img = Image.open(path).convert("RGB")
    arr = np.array(img).astype("float32") / 255.0  # [H,W,3]
    tensor = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0)  # [1,3,H,W]
    return tensor.to(device)


# ======================================================================
# Exportador SVG específico para RV (SVGFloorPlanParser / FloorPlanLoader)
# ======================================================================

# Reutilizamos el mismo mapeo de clases → (Grupo, Subtipo)
RV_CLASS_ID_2_SVG = CLASS_ID_2_SVG

# IDs de iconos en tu segmentación (coherentes con ICON_ID_WINDOW / ICON_ID_DOOR que ya usas)
ICON_ID_WINDOW = 1  # Ventana
ICON_ID_DOOR = 2    # Puerta


def _poly_points_to_str(poly, scale: float = 1.0) -> str:
    """Convierte un polígono (np.ndarray Nx2 o Shapely) a string 'x1,y1 x2,y2 ...'"""
    if hasattr(poly, "geoms"):
        # Es un MultiPolygon: tomamos el más grande
        poly = max(poly.geoms, key=lambda p: p.area)

    if hasattr(poly, "exterior"):
        # Es un objeto Shapely (Polygon)
        coords = np.array(poly.exterior.coords)
    else:
        coords = np.asarray(poly, dtype=float)
        
    pts = [f"{x * scale:.2f},{y * scale:.2f}" for x, y in coords]
    return " ".join(pts)


def _poly_bbox(poly):
    if hasattr(poly, "bounds"):
        # Shapely (minx, miny, maxx, maxy)
        return poly.bounds
        
    coords = np.asarray(poly, dtype=float)
    xs, ys = coords[:, 0], coords[:, 1]
    return float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())


def _poly_centroid(poly):
    if hasattr(poly, "centroid"):
        return poly.centroid.x, poly.centroid.y
        
    coords = np.asarray(poly, dtype=float)
    xs, ys = coords[:, 0], coords[:, 1]
    return float(xs.mean()), float(ys.mean())


def _poly_area(poly) -> float:
    if hasattr(poly, "area"):
        return poly.area
        
    coords = np.asarray(poly, dtype=float)
    if coords.shape[0] < 3:
        return 0.0
    x = coords[:, 0]
    y = coords[:, 1]
    return float(0.5 * np.abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def get_polygon_data_for_rv(postprocessor, prediction, th: float = 0.18):
    """Obtiene geometrías vectoriales limpias para exportar un SVG compatible con RV."""
    with torch.no_grad():
        H, W = prediction.shape[2], prediction.shape[3]
        img_size = (H, W)

        heatmaps, rooms, icons = split_prediction(prediction, img_size, postprocessor.split)

        polygons, types, room_polygons, room_types = get_polygons(
            (heatmaps, rooms, icons), th, postprocessor.opening_types
        )

    wall_polygons = []
    door_polygons = []
    window_polygons = []

    # IDs de iconos permitidos
    ALLOWED_ICON_IDS = {ICON_ID_DOOR, ICON_ID_WINDOW}

    for poly, info in zip(polygons, types):
        if not isinstance(info, dict):
            continue
        t_type = info.get("type")
        cls_id = info.get("class")

        if t_type == "wall":
            wall_polygons.append(poly)
        elif t_type == "icon":
            if cls_id in ALLOWED_ICON_IDS:
                if cls_id == ICON_ID_DOOR:
                    door_polygons.append(poly)
                elif cls_id == ICON_ID_WINDOW:
                    window_polygons.append(poly)
            # Otros iconos se ignoran para el SVG de RV

    # Limpieza de rooms muy pequeños (ruido)
    # Estrategia: Calcular área total y filtrar lo que sea < 1.5% (ajustable)
    total_area = sum(_poly_area(p) for p in room_polygons) or 1.0
    min_room_area = total_area * 0.015

    room_polygons_clean = []
    room_types_clean = []
    
    for poly, info in zip(room_polygons, room_types):
        a = _poly_area(poly)
        if a < min_room_area:
            continue
        room_polygons_clean.append(poly)
        room_types_clean.append(info)

    return room_polygons_clean, room_types_clean, wall_polygons, door_polygons, window_polygons


def export_floorplan_to_rv_svg(
    svg_path: str,
    room_polygons,
    room_types,
    wall_polygons,
    door_polygons,
    window_polygons,
    floor_index: int = 0,
    scale: float = 1.0,
):
    """Genera un SVG con estructura compatible con SVGFloorPlanParser y colores definidos."""
    
    # --- DOM SVG base ---
    doc = Document()
    svg_el = doc.createElement("svg")
    svg_el.setAttribute("xmlns", "http://www.w3.org/2000/svg")
    svg_el.setAttribute("version", "1.1")
    doc.appendChild(svg_el)

    model_g = doc.createElement("g")
    model_g.setAttribute("id", "Model")
    svg_el.appendChild(model_g)

    floor_g = doc.createElement("g")
    floor_g.setAttribute("class", "Floor")
    model_g.appendChild(floor_g)

    floorplan_g = doc.createElement("g")
    floorplan_g.setAttribute("class", "Floorplan")
    floorplan_g.setAttribute("id", f"Floor_{floor_index}")
    floor_g.appendChild(floorplan_g)

    # --- Rooms (Space ..) ---
    # Usamos COLOR_MAP_ES["Habitaciones"] para asignar colores
    room_color_map = COLOR_MAP_ES.get("Habitaciones", {})

    for idx, (poly, info) in enumerate(zip(room_polygons, room_types), start=1):
        cls_id = None
        if isinstance(info, dict):
            cls_id = info.get("class")
        
        # Mapeo de ID numérico a (Grupo, Subtipo) usando RV_CLASS_ID_2_SVG
        base_group, subtype = RV_CLASS_ID_2_SVG.get(cls_id, ("Space", "Undefined"))
        
        # Traducir subtype (inglés) a label español para buscar color (si es necesario)
        # O usar directamente el color si tenemos mapeo inverso. 
        # Como COLOR_MAP_ES usa claves en español ("Cocina", "Dormitorio"...), 
        # necesitamos saber qué label español corresponde a este subtype.
        # Por simplicidad, intentaremos buscar por índice si es posible o default.
        
        # Intento de obtener color:
        # 1. Buscar en room_classes por índice si cls_id coincide con índice (offset)
        #    room_classes tiene "Fondo"(0), "Exterior"(1), "Muro"(2), "Cocina"(3)...
        #    CLASS_ID_2_SVG: 3->Kitchen. 
        #    Entonces cls_id=3 => room_classes[3]="Cocina".
        
        fill_color = "#cccccc" # Default gris
        if isinstance(cls_id, int) and 0 <= cls_id < len(CPOOL_ROOMS):
            es_label = CPOOL_ROOMS[cls_id]
            if es_label in room_color_map:
                fill_color = room_color_map[es_label]
        
        css_class = f"Space {subtype}"
        room_g = doc.createElement("g")
        room_g.setAttribute("class", css_class)
        room_g.setAttribute("id", f"Space_{idx}")

        poly_el = doc.createElement("polygon")
        poly_el.setAttribute("points", _poly_points_to_str(poly, scale=scale))
        poly_el.setAttribute("fill", fill_color)
        poly_el.setAttribute("stroke", "none")
        room_g.appendChild(poly_el)

        name_g = doc.createElement("g")
        name_g.setAttribute("class", "NameLabel")
        text_el = doc.createElement("text")
        # Guardamos el nombre en inglés (subtype) para que el Loader de Unity lo entienda
        # (FloorPlanLoader usa TypeMappings.RoomNameMap que espera claves en inglés como "Kitchen")
        text_el.appendChild(doc.createTextNode(str(subtype)))
        
        # Opcional: poner el texto en una posición central
        cx, cy = _poly_centroid(poly)
        text_el.setAttribute("x", f"{cx*scale:.2f}")
        text_el.setAttribute("y", f"{cy*scale:.2f}")
        text_el.setAttribute("text-anchor", "middle")
        text_el.setAttribute("font-size", "12")
        text_el.setAttribute("fill", "black")
        
        name_g.appendChild(text_el)
        room_g.appendChild(name_g)

        floorplan_g.appendChild(room_g)

    # --- Walls + bboxes para asignar puertas/ventanas ---
    wall_groups = []
    wall_bboxes = []
    for idx, poly in enumerate(wall_polygons, start=1):
        css_class = "Wall StructuralWall"
        wall_g = doc.createElement("g")
        wall_g.setAttribute("class", css_class)
        wall_g.setAttribute("id", f"Wall_{idx}")

        poly_el = doc.createElement("polygon")
        poly_el.setAttribute("points", _poly_points_to_str(poly, scale=scale))
        poly_el.setAttribute("fill", "#000000") # Muros negros
        poly_el.setAttribute("stroke", "none")
        wall_g.appendChild(poly_el)

        floorplan_g.appendChild(wall_g)
        wall_groups.append(wall_g)
        wall_bboxes.append(_poly_bbox(poly))

    def _assign_opening_to_wall(open_poly):
        if not wall_groups:
            return None
        cx, cy = _poly_centroid(open_poly)
        best_idx = None
        best_dist = float("inf")
        for idx, bbox in enumerate(wall_bboxes):
            x1, y1, x2, y2 = bbox
            # Expandir bbox un poco por si el hueco está justo en el borde
            margin = 5.0 
            if (x1 - margin) <= cx <= (x2 + margin) and (y1 - margin) <= cy <= (y2 + margin):
                # Candidato válido, buscar el centro más cercano
                mx = 0.5 * (x1 + x2)
                my = 0.5 * (y1 + y2)
                d2 = (mx - cx) ** 2 + (my - cy) ** 2
                if d2 < best_dist:
                    best_dist = d2
                    best_idx = idx
        return best_idx

    # --- Doors ---
    door_color = COLOR_MAP_ES.get("Iconos", {}).get("Puerta", "#b15928")
    for idx, poly in enumerate(door_polygons, start=1):
        wall_idx = _assign_opening_to_wall(poly)
        if wall_idx is None:
            # Si no se asigna a muro, lo agregamos al root del floorplan (fallback)
            # Pero RV prefiere que estén dentro de Wall. 
            # Si es crítico, podríamos buscar el muro más cercano sin restricción de bbox.
            continue
            
        door_g = doc.createElement("g")
        door_g.setAttribute("class", "Door Single")
        door_g.setAttribute("id", f"Door_{wall_idx+1}_{idx}")

        poly_el = doc.createElement("polygon")
        poly_el.setAttribute("points", _poly_points_to_str(poly, scale=scale))
        poly_el.setAttribute("fill", door_color)
        door_g.appendChild(poly_el)

        wall_groups[wall_idx].appendChild(door_g)

    # --- Windows ---
    win_color = COLOR_MAP_ES.get("Iconos", {}).get("Ventana", "#8dd3c7")
    for idx, poly in enumerate(window_polygons, start=1):
        wall_idx = _assign_opening_to_wall(poly)
        if wall_idx is None:
            continue
        win_g = doc.createElement("g")
        win_g.setAttribute("class", "Window Fixed")
        win_g.setAttribute("id", f"Window_{wall_idx+1}_{idx}")

        poly_el = doc.createElement("polygon")
        poly_el.setAttribute("points", _poly_points_to_str(poly, scale=scale))
        poly_el.setAttribute("fill", win_color)
        win_g.appendChild(poly_el)

        wall_groups[wall_idx].appendChild(win_g)

    # Calcular viewBox para que se vea todo
    all_polys = room_polygons + wall_polygons + door_polygons + window_polygons
    if all_polys:
        min_x, min_y = float('inf'), float('inf')
        max_x, max_y = float('-inf'), float('-inf')
        for p in all_polys:
            min_x_p, min_y_p, max_x_p, max_y_p = _poly_bbox(p)
            min_x = min(min_x, min_x_p)
            min_y = min(min_y, min_y_p)
            max_x = max(max_x, max_x_p)
            max_y = max(max_y, max_y_p)
        
        width = (max_x - min_x) * scale
        height = (max_y - min_y) * scale
        # Margen
        margin = 20
        vx = (min_x * scale) - margin
        vy = (min_y * scale) - margin
        vw = width + (margin * 2)
        vh = height + (margin * 2)
        
        svg_el.setAttribute("viewBox", f"{vx:.2f} {vy:.2f} {vw:.2f} {vh:.2f}")
        svg_el.setAttribute("width", f"{vw:.2f}")
        svg_el.setAttribute("height", f"{vh:.2f}")

    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(doc.toprettyxml(indent="  "))


# ============================================================
# Helpers para limpiar / normalizar geometrías
# ============================================================

def _flatten_point_to_xy(pt):
    """
    Recibe un punto en formato raro (np.array anidado, lista dentro de lista, etc.)
    y devuelve (x, y) como tuple de float.

    Estrategia:
      - si es ndarray -> flatten -> tomar primeros 2
      - si es lista/tupla anidada -> recursivo para extraer todos los números
      - si no hay al menos 2 números válidos -> None
    """
    nums = []

    def collect_numbers(x):
        if isinstance(x, (list, tuple, np.ndarray)):
            for y in x:
                collect_numbers(y)
        else:
            # Intentar castear a float
            try:
                nums.append(float(x))
            except (TypeError, ValueError):
                pass

    collect_numbers(pt)

    if len(nums) >= 2:
        return (nums[0], nums[1])
    return None


def _normalize_coords_list(raw_coords):
    """
    raw_coords puede venir como:
      - np.ndarray shape (N,2)
      - lista de arrays [[x,y], [x,y], ...]
      - lista de arrays [[[x,y]], [[x,y]], ...]
      - etc.
    Devuelve una lista limpia de (x,y) tuples lista para Polygon/LineString.
    """
    if isinstance(raw_coords, np.ndarray):
        raw_coords = raw_coords.tolist()

    clean = []
    if isinstance(raw_coords, (list, tuple)):
        for pt in raw_coords:
            xy = _flatten_point_to_xy(pt)
            if xy is not None:
                clean.append(xy)

    return clean


# === NUEVO: Helper para incrustar la leyenda en el SVG ===
def _embed_legend_in_svg(svg_path, legend_map):
    try:
        with open(svg_path, "r") as f:
            svg_content = f.read()

        # Extraer dimensiones del viewBox
        viewbox_match = re.search(r'viewBox="([0-9\.\s]+)"', svg_content)
        if not viewbox_match:
            return  # No se puede modificar si no hay viewBox

        parts = viewbox_match.group(1).split()
        vx, vy, vw, vh = [float(p) for p in parts]

        # --- Generar SVG de la leyenda ---
        item_h = 25
        padding = 10
        font_size = 14
        rect_w = 20
        legend_items_svg = []
        current_y = padding

        for category, items in legend_map.items():
            # Título de categoría
            legend_items_svg.append(
                f'<text x="{padding}" y="{current_y}" font-size="{font_size + 2}" '
                f'font-weight="bold" fill="#333">{category}</text>'
            )
            current_y += item_h

            for label, color in items.items():
                legend_items_svg.append(
                    f'<rect x="{padding}" y="{current_y - font_size}" '
                    f'width="{rect_w}" height="{font_size}" fill="{color}" />'
                )
                legend_items_svg.append(
                    f'<text x="{padding + rect_w + 5}" y="{current_y}" '
                    f'font-size="{font_size}" fill="#333">{label}</text>'
                )
                current_y += item_h
            current_y += padding  # Espacio extra entre categorías

        legend_h = current_y
        legend_w = 250  # Ancho fijo para la leyenda

        legend_svg = f'<g transform="translate({vw + padding}, {padding})">'
        legend_svg += (
            f'<rect x="0" y="0" width="{legend_w}" height="{legend_h}" '
            f'fill="#f9f9f9" stroke="#e0e0e0" />'
        )
        legend_svg += "".join(legend_items_svg)
        legend_svg += "</g>"

        # --- Actualizar viewBox y combinar ---
        new_vw = vw + legend_w + (padding * 2)
        new_vh = max(vh, legend_h + (padding * 2))

        new_viewbox = f'viewBox="{vx} {vy} {new_vw} {new_vh}"'

        # Reemplazar viewBox y añadir leyenda antes de </svg>
        final_svg = svg_content.replace(viewbox_match.group(0), new_viewbox)
        final_svg = final_svg.replace("</svg>", f"{legend_svg}</svg>")

        with open(svg_path, "w") as f:
            f.write(final_svg)

    except Exception as e:
        print(f"❌ Error al incrustar leyenda en SVG: {e}")


# ============================================================
# Clase existente para export batch
# ============================================================

class SVGExporter:
    def __init__(self, model_path, data_folder, data_file="test_final.txt", thresh=0.30):
        self.postprocessor = FloorplanPostprocessor(model_path, thresh=thresh)
        self.postprocessor.load_data(data_folder, data_file)
        self.output_dir = "svg_exports"
        os.makedirs(self.output_dir, exist_ok=True)

    def export_sample(self, sample_index=0, export_type="basic"):
        try:
            self.postprocessor.data_iter = iter(self.postprocessor.dataloader)
            sample = None
            for _ in range(sample_index + 1):
                sample = self.postprocessor.get_next_sample()
                if sample is None:
                    print(f"No se encontró la muestra {sample_index}")
                    return None

            image = sample["image"].to(self.postprocessor.device)
            prediction = self.postprocessor.predict(image)

            pol_room_seg, pol_icon_seg = self.postprocessor.polygonize(
                prediction,
                th=0.18
            )

            folder = sample["folder"][0] if "folder" in sample else f"sample_{sample_index}"
            sample_id = folder.replace("/", "_").replace("\\", "_")

            if export_type == "basic":
                out_path = os.path.join(self.output_dir, f"{sample_id}_basic.svg")
                segmentation_to_svg(pol_room_seg, pol_icon_seg, out_path)
            elif export_type == "polygon":
                out_path = os.path.join(self.output_dir, f"{sample_id}_polygon.svg")
                create_polygon_svg(pol_room_seg, pol_icon_seg, out_path)
            elif export_type == "simple":
                out_path = os.path.join(self.output_dir, f"{sample_id}_simple.svg")
                create_detailed_svg(pol_room_seg, pol_icon_seg, out_path)
            elif export_type == "rv":
                out_path = os.path.join(self.output_dir, f"{sample_id}_rv.svg")
                (
                    room_polygons,
                    room_types,
                    wall_polygons,
                    door_polygons,
                    window_polygons,
                ) = get_polygon_data_for_rv(self.postprocessor, prediction, th=0.18)

                export_floorplan_to_rv_svg(
                    out_path,
                    room_polygons=room_polygons,
                    room_types=room_types,
                    wall_polygons=wall_polygons,
                    door_polygons=door_polygons,
                    window_polygons=window_polygons,
                    floor_index=0,
                    scale=1.0,
                )
            else:
                print(f"Tipo de exportación no válido: {export_type}")
                return None

            # === NUEVO: Incrustar la leyenda en el archivo SVG que acabamos de crear ===
            if out_path and os.path.exists(out_path):
                _embed_legend_in_svg(out_path, COLOR_MAP_ES)

            if not out_path:
                raise RuntimeError("No se generó la ruta de salida.")
            print(f"✅ SVG exportado: {out_path}")
            return out_path

        except Exception as e:
            print(f"❌ Error en export_sample: {e}")
            import traceback
            traceback.print_exc()
            return None

    def export_multiple_samples(self, num_samples=5, export_type="basic"):
        exported = []
        for i in range(num_samples):
            print(f"\n--- Exportando muestra {i} ---")
            path = self.export_sample(i, export_type)
            if path:
                exported.append(path)

        if exported:
            # Ya no necesitamos crear una leyenda separada ya que está incrustada en cada SVG
            print(
                f"\n🎉 Exportación completada: {len(exported)} archivos"
                f"\n   Carpeta: {self.output_dir}"
            )
        else:
            print("\n❌ No se exportaron archivos SVG")
        return exported


# ============================================================
# Pipeline principal para una imagen (lo que usas desde consola/API)
# ============================================================

@transaction.atomic
def process_floorplan_and_store(
    image_file_path,
    project_name="Proyecto automático",
    client_name=None,
    created_by_user_id=None,
    plan_name=None,
    model_path="checkpoints/model_best_val_loss_var.pth",
    thresh=0.30,
    output_dir="media/plan_exports",
    svg_export_type="basic",
):
    """
    Flujo:
      1. Project
      2. Asset imagen
      3. Plan
      4. Inferencia del modelo sobre esa imagen
      5. polygonize()
      6. SVG -> Asset svg
      7. Guardar geometrías en Space / Detection
      8. Retornar resumen
    """

    os.makedirs(output_dir, exist_ok=True)

    # 1. Crear/obtener Project
    project, _ = Project.objects.get_or_create(
        name=project_name,
        defaults={
            "client": client_name,
            "created_by": created_by_user_id,
        },
    )

    # 2. Asset original (kind='image')
    def _sha256_file(pth):
        h = hashlib.sha256()
        with open(pth, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()

    checksum = _sha256_file(image_file_path)

    with Image.open(image_file_path) as im:
        width_px, height_px = im.size
        dpi_info = im.info.get("dpi")
        if isinstance(dpi_info, (tuple, list)) and len(dpi_info) > 0:
            dpi = dpi_info[0]
        else:
            dpi = 72

    original_filename = os.path.basename(image_file_path)
    new_original_name = f"{uuid.uuid4().hex}_original_{original_filename}"
    final_image_path = os.path.join(output_dir, new_original_name)

    if os.path.abspath(image_file_path) != os.path.abspath(final_image_path):
        with open(image_file_path, "rb") as src, open(final_image_path, "wb") as dst:
            dst.write(src.read())

    original_asset = Asset.objects.create(
        project_id=project.id,
        kind="image",
        path=final_image_path,
        width_px=width_px,
        height_px=height_px,
        dpi=dpi,
        checksum=checksum,
        metadata={},
    )

    # 3. Plan
    if plan_name is None:
        plan_name = os.path.splitext(original_filename)[0]

    plan = Plan.objects.create(
        project_id=project.id,
        name=plan_name,
        base_asset_id=original_asset.id,
        status="draft",
        metadata={},
    )

    # 4. Inferencia con el modelo
    postprocessor = FloorplanPostprocessor(model_path, thresh=thresh)

    prediction = None
    tried = []

    # intento 1: preprocess_single_image + predict
    try:
        tried.append("preprocess_single_image+predict")
        image_tensor = postprocessor.preprocess_single_image(image_file_path)
        image_tensor = image_tensor.to(postprocessor.device)
        prediction = postprocessor.predict(image_tensor)
    except AttributeError:
        pass

    # intento 2: predict_from_path
    if prediction is None:
        try:
            tried.append("predict_from_path")
            prediction = postprocessor.predict_from_path(image_file_path)
        except AttributeError:
            pass

    # intento 3: fallback manual
    if prediction is None:
        tried.append("fallback_basic_tensor+predict")
        image_tensor = _basic_load_image_as_tensor(image_file_path, postprocessor.device)
        prediction = postprocessor.predict(image_tensor)

    if prediction is None:
        raise RuntimeError(f"No se pudo obtener predicción del modelo. Intentos: {tried}")

    pol_room_seg, pol_icon_seg = postprocessor.polygonize(
        prediction,
        th=0.18
    )

    # 5. Generar SVG
    sample_id = os.path.splitext(original_filename)[0]
    svg_filename = f"{uuid.uuid4().hex}_{sample_id}.svg"
    svg_path = os.path.join(output_dir, svg_filename)

    if svg_export_type == "basic":
        segmentation_to_svg(pol_room_seg, pol_icon_seg, svg_path)
    elif svg_export_type == "polygon":
        create_polygon_svg(pol_room_seg, pol_icon_seg, svg_path)
    elif svg_export_type == "simple":
        create_detailed_svg(pol_room_seg, pol_icon_seg, svg_path)
    elif svg_export_type == "rv":
        (
            room_polygons,
            room_types,
            wall_polygons,
            door_polygons,
            window_polygons,
        ) = get_polygon_data_for_rv(postprocessor, prediction, th=0.18)

        export_floorplan_to_rv_svg(
            svg_path,
            room_polygons=room_polygons,
            room_types=room_types,
            wall_polygons=wall_polygons,
            door_polygons=door_polygons,
            window_polygons=window_polygons,
            floor_index=0,
            scale=1.0,
        )
    else:
        segmentation_to_svg(pol_room_seg, pol_icon_seg, svg_path)

    # === NUEVO: Incrustar la leyenda en el archivo SVG que acabamos de crear ===
    if os.path.exists(svg_path):
        _embed_legend_in_svg(svg_path, COLOR_MAP_ES)

    svg_asset = Asset.objects.create(
        project_id=project.id,
        kind="svg",
        path=svg_path,
        checksum=None,
        metadata={"source_plan": str(plan.id)},
    )

    # actualizar Plan -> analyzed y meter referencia al SVG en metadata
    plan.status = "analyzed"
    plan.metadata = {
        **(plan.metadata or {}),
        "svg_asset_id": str(svg_asset.id),
        "analysis_timestamp": datetime.utcnow().isoformat(),
    }
    plan.save()

    # 6. Guardar resultados geométricos
    created_spaces = []
    created_detections = []

    # --- Rooms -> Space + Detection ---
    for room_obj in pol_room_seg:
        # Detectar formato flexible
        if isinstance(room_obj, np.ndarray):
            raw_coords = room_obj
            room_label = "room"
            score_val = None
        elif (
            isinstance(room_obj, (list, tuple))
            and len(room_obj) > 0
            and isinstance(room_obj[0], (list, tuple, np.ndarray))
        ):
            # lista de puntos tipo [(x,y), ...] o [[[x,y]],...]
            raw_coords = room_obj
            room_label = "room"
            score_val = None
        else:
            # asumimos dict con 'polygon' / 'coords' / 'points'
            room_label = room_obj.get("label", "room")
            score_val = room_obj.get("score")
            raw_coords = (
                room_obj.get("polygon")
                or room_obj.get("coords")
                or room_obj.get("points")
                or []
            )

        coords_clean = _normalize_coords_list(raw_coords)

        # necesitamos al menos 3 puntos para polígono
        if len(coords_clean) < 3:
            continue

        # cerrar polígono
        if coords_clean[0] != coords_clean[-1]:
            coords_clean = coords_clean + [coords_clean[0]]

        # intentar crear la geometría. si falla, saltamos esa room.
        try:
            poly_geom = Polygon(coords_clean, srid=0)
        except Exception:
            continue

        sp = Space.objects.create(
            plan_id=plan.id,
            room_type_id=None,
            name=room_label,
            level=0,
            height_m=None,
            geom=poly_geom,
        )
        created_spaces.append(sp)

        cat_name = f"space_{room_label}"
        category, _ = Category.objects.get_or_create(name=cat_name)

        det = Detection.objects.create(
            asset_id=original_asset.id,
            plan_id=plan.id,
            model_name="floorplan-model",
            model_version="v1",
            score=score_val,
            category_id=category.id,
            bbox=None,
            mask_rle=None,
            geom=poly_geom,
            linked_table="spaces",
            linked_id=sp.id,
        )
        created_detections.append(det)

    # --- Icons -> Detection ---
    for icon_obj in pol_icon_seg:
        if isinstance(icon_obj, np.ndarray):
            raw_coords = icon_obj
            icon_label = "icon"
            score_val = None
            bbox_val = None
        elif (
            isinstance(icon_obj, (list, tuple))
            and len(icon_obj) > 0
            and isinstance(icon_obj[0], (list, tuple, np.ndarray))
        ):
            raw_coords = icon_obj
            icon_label = "icon"
            score_val = None
            bbox_val = None
        else:
            icon_label = icon_obj.get("label", "icon")
            score_val = icon_obj.get("score")
            bbox_val = icon_obj.get("bbox")
            raw_coords = (
                icon_obj.get("polygon")
                or icon_obj.get("coords")
                or icon_obj.get("points")
                or []
            )

        coords_clean = _normalize_coords_list(raw_coords)

        geom_val = None
        if len(coords_clean) == 2:
            # LineString
            try:
                geom_val = LineString(coords_clean, srid=0)
            except Exception:
                geom_val = None
        elif len(coords_clean) >= 3:
            # Polígono
            if coords_clean[0] != coords_clean[-1]:
                coords_clean = coords_clean + [coords_clean[0]]
            try:
                geom_val = Polygon(coords_clean, srid=0)
            except Exception:
                geom_val = None

        category, _ = Category.objects.get_or_create(name=icon_label)

        det = Detection.objects.create(
            asset_id=original_asset.id,
            plan_id=plan.id,
            model_name="floorplan-model",
            model_version="v1",
            score=score_val,
            category_id=category.id,
            bbox=bbox_val,
            mask_rle=None,
            geom=geom_val,
            linked_table=None,
            linked_id=None,
        )
        created_detections.append(det)

    # 7. Ya no creamos leyenda SVG global separada (comentada)
    # legend_path = os.path.join(output_dir, "legend.svg")
    # if not os.path.exists(legend_path):
    #     create_svg_legend(legend_path)

    # 8. Resumen final
    return {
        "project_id": str(project.id),
        "plan_id": str(plan.id),
        "original_asset_id": str(original_asset.id),
        "svg_asset_id": str(svg_asset.id),
        "svg_path": svg_path,
        "num_spaces": len(created_spaces),
        "num_detections": len(created_detections),
    }


def main():
    MODEL_PATH = "checkpoints/model_best_val_loss_var.pth"
    DATA_FOLDER = "plans/plania_ml/data"
    DATA_FILE = "test_final.txt"

    try:
        exporter = SVGExporter(MODEL_PATH, DATA_FOLDER, DATA_FILE, thresh=0.30)
        exporter.export_multiple_samples(num_samples=3, export_type="basic")
    except Exception as e:
        print(f"❌ Error en main: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
