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
from plans.plania_ml.plania_core.postproc.walls_vectorize import vectorize_wall_mask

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

# =====================================================================
# Mapa de traducción de subtipos de rooms (inglés → español)
# =====================================================================
SUBTYPE_TO_ES = {
    "Outdoor":    "Exterior",
    "Kitchen":    "Cocina",
    "LivingRoom": "Sala de Estar",
    "Bedroom":    "Dormitorio",
    "Bath":       "Baño",
    "Entry":      "Entrada",
    "Railing":    "Barandilla",
    "Storage":    "Almacén",
    "Garage":     "Garaje",
    "Undefined":  "Indefinido",
}

# =====================================================================
# Taxonomía de clases de room (coherente con RV_CLASS_ID_2_SVG / room_classes):
#   1=Exterior 2=Muro 3=Cocina 4=Sala 5=Dormitorio 6=Baño 7=Entrada
#   8=Barandilla 9=Almacén 10=Garaje 11=Indefinido
# ---------------------------------------------------------------------
# Clases de cuarto "reales": cada celda cerrada por muros toma el tipo de la
# clase real con MÁS píxeles en su interior (voto de mayoría). Si la celda no
# tiene ningún píxel de cuarto real, queda como 'Indefinido' (suelo plomo).
# =====================================================================
REAL_ROOM_CLASSES = (3, 4, 5, 6, 7, 9, 10)  # Cocina, Sala, Dorm, Baño, Entrada, Almacén, Garaje
ROOM_CLS_UNDEFINED = 11


# =====================================================================
# Helpers de post-procesado geométrico
# =====================================================================

try:
    from shapely.geometry import Polygon as ShapelyPolygon
    _HAS_SHAPELY = True
except ImportError:
    _HAS_SHAPELY = False


def _simplify_polygon(poly, tolerance=2.0):
    """
    Simplifica un polígono con el algoritmo Douglas-Peucker.
    Reduce vértices innecesarios para un SVG más limpio.
    Admite arrays numpy y objetos Shapely.
    """
    if hasattr(poly, 'simplify'):
        # Es un polígono Shapely
        simplified = poly.simplify(tolerance, preserve_topology=True)
        if simplified.is_empty:
            return poly
        return simplified

    if not _HAS_SHAPELY:
        return poly

    coords = np.asarray(poly, dtype=float)
    if coords.ndim != 2 or coords.shape[1] < 2 or coords.shape[0] < 3:
        return poly

    # Cerrar el polígono
    if not np.array_equal(coords[0], coords[-1]):
        coords = np.vstack([coords, coords[0]])

    try:
        shapely_poly = ShapelyPolygon(coords)
        if not shapely_poly.is_valid:
            shapely_poly = shapely_poly.buffer(0)
        simplified = shapely_poly.simplify(tolerance, preserve_topology=True)
        if simplified.is_empty or not simplified.exterior:
            return poly
        return np.array(simplified.exterior.coords)
    except Exception:
        return poly


def _snap_to_manhattan(poly, angle_threshold=8.0):
    """
    Alinea segmentos casi-horizontales o casi-verticales de un polígono
    exactamente a los ejes H/V. Elimina el "temblequeo" de los muros.
    """
    if hasattr(poly, 'exterior'):
        coords = np.array(poly.exterior.coords, dtype=float)
    else:
        coords = np.asarray(poly, dtype=float)

    if coords.ndim != 2 or coords.shape[0] < 3:
        return poly

    new_coords = [coords[0].copy()]
    for i in range(1, len(coords)):
        dx = coords[i][0] - new_coords[-1][0]
        dy = coords[i][1] - new_coords[-1][1]
        length = np.hypot(dx, dy)
        if length < 1e-6:
            new_coords.append(coords[i].copy())
            continue
        angle = np.degrees(np.arctan2(abs(dy), abs(dx)))
        new_pt = coords[i].copy()
        if angle < angle_threshold:
            # Casi horizontal → forzar misma Y que el punto anterior
            new_pt[1] = new_coords[-1][1]
        elif angle > (90.0 - angle_threshold):
            # Casi vertical → forzar misma X que el punto anterior
            new_pt[0] = new_coords[-1][0]
        new_coords.append(new_pt)

    result = np.array(new_coords)
    if hasattr(poly, 'exterior') and _HAS_SHAPELY:
        try:
            return ShapelyPolygon(result)
        except Exception:
            pass
    return result


def _merge_collinear_walls(wall_polygons, axis_tol=6.0, gap_tol=12.0):
    """
    Fusiona muros rectangulares que estan en la misma linea (colineales).
    Dos muros se fusionan si:
      - Ambos son horizontales (o ambos verticales)
      - Su eje central esta a <= axis_tol px de distancia
      - Su grosor es similar (+/- axis_tol)
      - La brecha entre ellos es <= gap_tol
    Devuelve una nueva lista de wall_polygons con los muros fusionados.
    """
    if len(wall_polygons) < 2:
        return wall_polygons

    # Clasificar muros como H (horizontal) o V (vertical)
    wall_info = []
    for poly in wall_polygons:
        bbox = _poly_bbox(poly)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        is_h = w >= h
        # Eje central: para H es cy, para V es cx
        if is_h:
            axis_pos = (bbox[1] + bbox[3]) / 2  # cy
            thickness = h
            span_min = bbox[0]
            span_max = bbox[2]
        else:
            axis_pos = (bbox[0] + bbox[2]) / 2  # cx
            thickness = w
            span_min = bbox[1]
            span_max = bbox[3]
        wall_info.append({
            "poly": poly,
            "bbox": bbox,
            "is_h": is_h,
            "axis_pos": axis_pos,
            "thickness": thickness,
            "span_min": span_min,
            "span_max": span_max,
            "merged": False,
        })

    result = []
    for i in range(len(wall_info)):
        if wall_info[i]["merged"]:
            continue
        group = [i]
        for j in range(i + 1, len(wall_info)):
            if wall_info[j]["merged"]:
                continue
            wi = wall_info[i]
            wj = wall_info[j]
            # Misma orientacion?
            if wi["is_h"] != wj["is_h"]:
                continue
            # Mismo eje (dentro de tolerancia)?
            if abs(wi["axis_pos"] - wj["axis_pos"]) > axis_tol:
                continue
            # Grosor similar?
            if abs(wi["thickness"] - wj["thickness"]) > axis_tol:
                continue
            # Solapamiento o brecha pequeña en el eje de span?
            # Verificar contra el span acumulado del grupo
            g_span_min = min(wall_info[k]["span_min"] for k in group)
            g_span_max = max(wall_info[k]["span_max"] for k in group)
            gap = max(0, wj["span_min"] - g_span_max, g_span_min - wj["span_max"])
            if gap <= gap_tol:
                group.append(j)
                wall_info[j]["merged"] = True

        if len(group) == 1:
            result.append(wall_info[i]["poly"])
        else:
            # Fusionar: crear un rectangulo que cubra todo el span
            all_in_group = [wall_info[k] for k in group]
            span_min = min(w["span_min"] for w in all_in_group)
            span_max = max(w["span_max"] for w in all_in_group)
            avg_axis = sum(w["axis_pos"] for w in all_in_group) / len(all_in_group)
            max_thickness = max(w["thickness"] for w in all_in_group)
            half_t = max_thickness / 2

            if all_in_group[0]["is_h"]:
                # Muro horizontal fusionado
                merged_poly = np.array([
                    [span_min, avg_axis - half_t],
                    [span_max, avg_axis - half_t],
                    [span_max, avg_axis + half_t],
                    [span_min, avg_axis + half_t],
                ])
            else:
                # Muro vertical fusionado
                merged_poly = np.array([
                    [avg_axis - half_t, span_min],
                    [avg_axis + half_t, span_min],
                    [avg_axis + half_t, span_max],
                    [avg_axis - half_t, span_max],
                ])
            result.append(merged_poly)

    return result



def _repair_wall_gaps(wall_polygons, gap_threshold=15.0):
    """
    Detecta brechas pequeñas entre extremos de muros y las cierra con un
    muro rectangular de relleno. Garantiza la integridad del plano.

    Heurística:
      - Cada muro tiene 2 extremos (lados cortos del bbox).
      - Si el extremo de un muro no tiene ningún vecino a < 3 px (ya conectado)
        pero sí encuentra uno entre 3 y gap_threshold px, se agrega un relleno.
    """
    if len(wall_polygons) < 2:
        return wall_polygons

    def _wall_endpoints(poly):
        """Centros de los dos lados cortos del bbox (los extremos del muro)."""
        bbox = _poly_bbox(poly)
        cx = 0.5 * (bbox[0] + bbox[2])
        cy = 0.5 * (bbox[1] + bbox[3])
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        if w >= h:  # muro horizontal → extremos izq/der
            return [(float(bbox[0]), float(cy)), (float(bbox[2]), float(cy))]
        else:       # muro vertical → extremos arriba/abajo
            return [(float(cx), float(bbox[1])), (float(cx), float(bbox[3]))]

    endpoints = [_wall_endpoints(p) for p in wall_polygons]
    extra_walls = []
    added_pairs = set()  # evitar agregar el mismo relleno dos veces

    for i in range(len(wall_polygons)):
        for ep_i in endpoints[i]:
            best_dist = float('inf')
            best_ep = None
            best_j = None

            for j in range(len(wall_polygons)):
                if i == j:
                    continue
                for ep_j in endpoints[j]:
                    d = np.hypot(ep_i[0] - ep_j[0], ep_i[1] - ep_j[1])
                    if d < best_dist:
                        best_dist = d
                        best_ep = ep_j
                        best_j = j

            # Solo rellenar brechas reales (no ya conectados ni demasiado lejanos)
            if best_ep is None or best_dist < 2.0 or best_dist > gap_threshold:
                continue

            pair_key = tuple(sorted([(i, round(ep_i[0]), round(ep_i[1])),
                                     (best_j, round(best_ep[0]), round(best_ep[1]))]))
            if pair_key in added_pairs:
                continue
            added_pairs.add(pair_key)

            # Crear un rectángulo fino entre ep_i y best_ep
            dx = best_ep[0] - ep_i[0]
            dy = best_ep[1] - ep_i[1]
            length = max(np.hypot(dx, dy), 1e-6)
            thickness = 4.0
            nx = -dy / length * thickness / 2
            ny = dx / length * thickness / 2
            filler = np.array([
                [ep_i[0] + nx, ep_i[1] + ny],
                [ep_i[0] - nx, ep_i[1] - ny],
                [best_ep[0] - nx, best_ep[1] - ny],
                [best_ep[0] + nx, best_ep[1] + ny],
            ])
            extra_walls.append(filler)

    return wall_polygons + extra_walls


def _deduplicate_openings(polygons, overlap_threshold=0.4):
    """
    Elimina puertas/ventanas dupicadas (misma posición, detectadas varias veces).
    Conserva la de mayor área cuando hay solapamiento > overlap_threshold.
    """
    if len(polygons) <= 1:
        return polygons

    keep = []
    used = set()

    for i, p1 in enumerate(polygons):
        if i in used:
            continue
        best = p1
        best_area = _poly_area(p1)
        b1 = _poly_bbox(p1)
        area1 = max((b1[2] - b1[0]) * (b1[3] - b1[1]), 1.0)

        for j in range(i + 1, len(polygons)):
            if j in used:
                continue
            p2 = polygons[j]
            b2 = _poly_bbox(p2)
            area2 = max((b2[2] - b2[0]) * (b2[3] - b2[1]), 1.0)

            x_ov = max(0.0, min(b1[2], b2[2]) - max(b1[0], b2[0]))
            y_ov = max(0.0, min(b1[3], b2[3]) - max(b1[1], b2[1]))
            intersection = x_ov * y_ov

            if intersection / min(area1, area2) > overlap_threshold:
                used.add(j)
                a2 = _poly_area(p2)
                if a2 > best_area:
                    best = p2
                    best_area = a2

        keep.append(best)

    return keep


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


def _vectorize_walls_from_segmentation(pol_room_seg: np.ndarray,
                                       wall_class_id: int = 2,
                                       thickness: float = 5.0) -> list:
    """
    Estrategia D1: extrae muros a partir de la máscara de segmentación
    usando esqueletonización + Hough Lines + merging de colineales.
    Devuelve lista de polígonos rectangulares (np.ndarray Nx2).
    """
    wall_mask = ((pol_room_seg == wall_class_id) * 255).astype(np.uint8)
    if wall_mask.sum() == 0:
        return []
    try:
        segments = vectorize_wall_mask(
            wall_mask, skeletonize=True,
            min_len=15, max_gap=8,
            ang_tol=6.0, gap_tol=10.0
        )
    except Exception:
        return []

    wall_polys = []
    for (x1, y1), (x2, y2) in segments:
        dx, dy = x2 - x1, y2 - y1
        L = max(np.hypot(dx, dy), 1e-6)
        nx = -dy / L * thickness / 2
        ny =  dx / L * thickness / 2
        poly = np.array([
            [x1 + nx, y1 + ny],
            [x1 - nx, y1 - ny],
            [x2 - nx, y2 - ny],
            [x2 + nx, y2 + ny],
        ])
        wall_polys.append(poly)
    return wall_polys


def _regularize_room_polygon(poly, coverage_threshold: float = 0.82):
    """
    Estrategia D2: si un room polygon tiene forma muy rectangular,
    sustituirlo por su Minimum Rotated Rectangle (MRR).
    Esto fuerza angulos rectos en rooms casi-cuadrados/rectangulares.
    """
    if not _HAS_SHAPELY:
        return poly
    try:
        coords = np.asarray(poly, dtype=float)
        if coords.shape[0] < 4:
            return poly
        sp = ShapelyPolygon(coords)
        if not sp.is_valid:
            sp = sp.buffer(0)
        if sp.area < 1.0:
            return poly
        mrr = sp.minimum_rotated_rectangle
        # Usar MRR solo si cubre >=82% del area original
        if mrr.area > 0 and sp.area / mrr.area >= coverage_threshold:
            return np.array(mrr.exterior.coords)
    except Exception:
        pass
    return poly


def _recover_missing_walls(wall_polygons, wall_seg_mask, canvas_size, scale=1.0,
                           min_area=80):
    """
    Recupera muros que SÍ están en la segmentación por píxel pero que el
    vectorizador basado en líneas no extrajo. Devuelve polígonos de muro EXTRA.

    Para que SIEMPRE salgan rectos, separamos el mapa de muro faltante en corridas
    HORIZONTALES y VERTICALES (apertura morfológica direccional) y de cada corrida
    tomamos su caja delimitadora = rectángulo recto alineado a ejes. Así también
    recuperamos muros en L (aparecen como una pieza H + una V) sin generar
    triángulos.
    """
    import cv2 as _cv2

    H, W = canvas_size
    if wall_seg_mask is None or H <= 0 or W <= 0:
        return []

    seg = (np.asarray(wall_seg_mask) > 0).astype(np.uint8) * 255
    k3 = _cv2.getStructuringElement(_cv2.MORPH_RECT, (3, 3))
    seg = _cv2.morphologyEx(seg, _cv2.MORPH_CLOSE, k3, iterations=1)  # cierra micro-huecos

    # Máscara de los muros YA vectorizados (dilatada ligeramente) para no duplicar.
    have = np.zeros((H, W), dtype=np.uint8)
    for poly in wall_polygons:
        coords = np.array(poly.exterior.coords) if hasattr(poly, "exterior") else np.asarray(poly, dtype=float)
        if coords.ndim == 2 and coords.shape[0] >= 3:
            pts = (coords * scale).astype(np.int32)
            _cv2.fillPoly(have, [pts], 255)
    have = _cv2.dilate(have, k3, iterations=1)

    missing = _cv2.bitwise_and(seg, _cv2.bitwise_not(have))

    max_thickness = max(10.0, 0.05 * min(H, W))   # grosor máximo de un muro
    min_run = max(12, int(0.04 * max(H, W)))       # longitud mínima de un muro recto

    boxes = []

    # Muros HORIZONTALES: abrir con un kernel ANCHO y bajo deja solo las corridas
    # horizontales; su bounding box es un rectángulo recto.
    h_kernel = _cv2.getStructuringElement(_cv2.MORPH_RECT, (min_run, 1))
    horiz = _cv2.morphologyEx(missing, _cv2.MORPH_OPEN, h_kernel, iterations=1)
    cnts_h, _ = _cv2.findContours(horiz, _cv2.RETR_EXTERNAL, _cv2.CHAIN_APPROX_SIMPLE)
    for cnt in cnts_h:
        x, y, w, h = _cv2.boundingRect(cnt)
        if w * h < min_area or h > max_thickness or w < 2 * h:
            continue
        boxes.append((x, y, w, h))

    # Muros VERTICALES: kernel ALTO y estrecho.
    v_kernel = _cv2.getStructuringElement(_cv2.MORPH_RECT, (1, min_run))
    vert = _cv2.morphologyEx(missing, _cv2.MORPH_OPEN, v_kernel, iterations=1)
    cnts_v, _ = _cv2.findContours(vert, _cv2.RETR_EXTERNAL, _cv2.CHAIN_APPROX_SIMPLE)
    for cnt in cnts_v:
        x, y, w, h = _cv2.boundingRect(cnt)
        if w * h < min_area or w > max_thickness or h < 2 * w:
            continue
        boxes.append((x, y, w, h))

    # Cada corrida recta -> un rectángulo (4 puntos) alineado a ejes.
    extra = []
    for (x, y, w, h) in boxes:
        rect = np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], dtype=float)
        if scale != 1.0:
            rect = rect / scale
        extra.append(rect)
    return extra


def _stairs_from_seg(stair_seg_mask, canvas_size, scale=1.0, min_area=150):
    """
    Infiere las ESCALERAS del plano a partir de la segmentación 'Barandilla/Railing'
    (clase 8), que es como CubiCasa/FloorTrans marca las escaleras. Devuelve una
    lista de polígonos (un tramo de escalera por componente conexa).
    """
    import cv2 as _cv2

    H, W = canvas_size
    if stair_seg_mask is None or H <= 0 or W <= 0:
        return []

    m = (np.asarray(stair_seg_mask) > 0).astype(np.uint8) * 255
    # Cierre FUERTE: la escalera viene como escalones (líneas paralelas) o píxeles
    # dispersos; los fusionamos en un bloque sólido antes de extraer el contorno.
    k5 = _cv2.getStructuringElement(_cv2.MORPH_RECT, (5, 5))
    m = _cv2.morphologyEx(m, _cv2.MORPH_CLOSE, k5, iterations=3)
    m = _cv2.morphologyEx(
        m, _cv2.MORPH_OPEN, _cv2.getStructuringElement(_cv2.MORPH_RECT, (3, 3)), iterations=1
    )

    contours, _ = _cv2.findContours(m, _cv2.RETR_EXTERNAL, _cv2.CHAIN_APPROX_SIMPLE)
    stairs = []
    for cnt in contours:
        if _cv2.contourArea(cnt) < min_area:
            continue
        eps = 0.02 * _cv2.arcLength(cnt, True)
        approx = _cv2.approxPolyDP(cnt, eps, True).reshape(-1, 2).astype(float)
        if len(approx) < 3:
            continue
        if scale != 1.0:
            approx = approx / scale
        stairs.append(approx)
    return stairs


def _rooms_from_wall_cells(wall_polygons, room_seg_2D, canvas_size, scale=1.0,
                           min_cell_area=200, extra_barrier=None):
    """
    Particiona el interior del plano en CELDAS cerradas por los muros y asigna a
    cada celda un único tipo de habitación por VOTO DE MAYORÍA de los píxeles de
    la segmentación del modelo (room_seg_2D = mapa de clase por píxel, HxW).

    Igual que hace el FloorPlanLoader de Unity con los suelos, pero en la fase de
    inferencia: el polígono de cada celda sigue el borde interior de las paredes,
    de modo que el suelo queda dividido por cuarto y NUNCA se desborda al vecino.
    El tipo es la clase "real" (REAL_ROOM_CLASSES) con más píxeles dentro de la
    celda; si la celda no tiene ningún píxel de cuarto real, queda 'Indefinido'.

    Devuelve (room_polygons, room_types) en el mismo formato que get_polygons:
    room_types = [{'type': 'room', 'class': <id>}, ...].
    """
    import cv2 as _cv2

    H, W = canvas_size
    if H <= 0 or W <= 0:
        return [], []

    # 1) Máscara de muros (rasterizamos los polígonos de pared ya limpios).
    wall_mask = np.zeros((H, W), dtype=np.uint8)
    for poly in wall_polygons:
        coords = np.array(poly.exterior.coords) if hasattr(poly, "exterior") else np.asarray(poly, dtype=float)
        if coords.ndim == 2 and coords.shape[0] >= 3:
            pts = (coords * scale).astype(np.int32)
            _cv2.fillPoly(wall_mask, [pts], 255)

    # Barrera extra: la segmentación de muros por píxel. Así las celdas se separan
    # también donde hay muro detectado aunque no se haya vectorizado, y el suelo
    # nunca tapa una pared (era la causa de que "se perdieran" muros).
    if extra_barrier is not None:
        wall_mask[np.asarray(extra_barrier) > 0] = 255

    # 2) Flood-fill desde una esquina: marca el EXTERIOR (los muros lo frenan).
    free = (wall_mask == 0).astype(np.uint8) * 255
    ff_mask = np.zeros((H + 2, W + 2), dtype=np.uint8)
    _cv2.floodFill(free, ff_mask, (0, 0), 128)
    # Interior cerrado = libre de muro y NO alcanzado por el flood exterior.
    enclosed = ((free != 128) & (wall_mask == 0)).astype(np.uint8)

    # 3) Cada componente conexa es un cuarto delimitado por muros.
    num, labels = _cv2.connectedComponents(enclosed, connectivity=4)

    room_polygons = []
    room_types = []
    for comp in range(1, num):
        comp_mask = labels == comp
        if int(comp_mask.sum()) < min_cell_area:
            continue

        # 4) Voto de mayoría entre las clases REALES dentro de la celda.
        vals, counts = np.unique(room_seg_2D[comp_mask], return_counts=True)
        winner = ROOM_CLS_UNDEFINED
        best = 0
        for v, c in zip(vals, counts):
            if int(v) in REAL_ROOM_CLASSES and c > best:
                best = c
                winner = int(v)

        # 5) Contorno de la celda (bordeado por los muros) -> polígono.
        comp_u8 = comp_mask.astype(np.uint8) * 255
        contours, _ = _cv2.findContours(comp_u8, _cv2.RETR_EXTERNAL, _cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        cnt = max(contours, key=_cv2.contourArea)
        eps = 0.01 * _cv2.arcLength(cnt, True)
        approx = _cv2.approxPolyDP(cnt, eps, True).reshape(-1, 2).astype(float)
        if len(approx) < 3:
            continue
        if scale != 1.0:
            approx = approx / scale

        room_polygons.append(approx)
        room_types.append({"type": "room", "class": winner})

    return room_polygons, room_types


def get_polygon_data_for_rv(postprocessor, prediction, th: float = 0.18):
    """Obtiene geometrías vectoriales limpias para exportar un SVG compatible con RV."""
    with torch.no_grad():
        H, W = prediction.shape[2], prediction.shape[3]
        img_size = (H, W)

        heatmaps, rooms, icons = split_prediction(prediction, img_size, postprocessor.split)

        # Clase de cuarto por píxel ANTES de que get_polygons ponga a cero los
        # canales de muro/barandilla (mutación in-place). Conservamos muros (2) y
        # barandillas/escaleras (8) para usarlos como barrera al partir las celdas,
        # recuperar muros perdidos e inferir las escaleras.
        room_seg_2D = np.argmax(rooms, axis=0)
        # Muros: argmax==2 + píxeles donde el muro casi gana (prob alta). Recupera
        # paredes interiores que el argmax perdió por poco.
        wall_prob = np.asarray(rooms[2])
        wall_seg_mask = ((room_seg_2D == 2) | (wall_prob >= 0.40)).astype(np.uint8)
        # Escaleras: usamos la PROBABILIDAD de 'Barandilla' (clase 8), no solo el
        # argmax, porque el modelo a veces clasifica la escalera como 'Entrada' y la
        # perderíamos. Umbral bajo porque 'Barandilla' es una clase rara.
        stair_prob = np.asarray(rooms[8])
        stair_seg_mask = ((room_seg_2D == 8) | (stair_prob >= 0.15)).astype(np.uint8)
        # Diagnóstico: si el modelo casi no activa 'Barandilla' (clase 8), las
        # escaleras NO se pueden inferir desde la segmentación (límite del modelo).
        try:
            print(
                f"[escaleras] max prob barandilla={float(stair_prob.max()):.3f} "
                f"px(seg>=umbral)={int(stair_seg_mask.sum())}"
            )
        except Exception:
            pass
        barrier_mask = ((wall_seg_mask > 0) | (stair_seg_mask > 0)).astype(np.uint8)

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

    # \u2500\u2500 Limpieza de rooms \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    # 1. Eliminar clases irrelevantes para el plano interior
    # 2. Filtrar rooms muy pequeños (subir de 1.5% a 3%)
    # Las habitaciones ya NO se toman de los polígonos del modelo (se desbordan
    # de los muros e invaden cuartos vecinos). Se generan más abajo como celdas
    # cerradas por las paredes, con tipo por voto de mayoría de píxeles
    # (ver _rooms_from_wall_cells). room_polygons_clean se asigna ahí.

    # \u2500\u2500 Limpieza de muros \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    # Filtrar muros muy pequeños (< 5% de la mediana de área de muro)
    if wall_polygons:
        wall_areas = [_poly_area(p) for p in wall_polygons]
        median_wall = sorted(wall_areas)[len(wall_areas) // 2]
        min_wall_area = max(30.0, median_wall * 0.05)
        wall_polygons = [p for p, a in zip(wall_polygons, wall_areas) if a >= min_wall_area]

    # \u2500\u2500 Limpieza de iconos \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    min_opening_area = 25.0  # px² mínimos para puerta/ventana válida
    door_polygons   = [p for p in door_polygons   if _poly_area(p) >= min_opening_area]
    window_polygons = [p for p in window_polygons if _poly_area(p) >= min_opening_area]

    # \u2500\u2500 Reparación de brechas entre muros \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    wall_polygons = _repair_wall_gaps(wall_polygons, gap_threshold=15.0)

    # \u2500\u2500 Simplificación Doug-Peucker \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    wall_polygons       = [_simplify_polygon(p, tolerance=1.5) for p in wall_polygons]
    door_polygons       = [_simplify_polygon(p, tolerance=1.0) for p in door_polygons]
    window_polygons     = [_simplify_polygon(p, tolerance=1.0) for p in window_polygons]

    # ━━ Alineación Manhattan de muros ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    wall_polygons = [_snap_to_manhattan(p, angle_threshold=8.0) for p in wall_polygons]

    # ━━ Fusión de muros colineales ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    wall_polygons = _merge_collinear_walls(wall_polygons, axis_tol=6.0, gap_tol=12.0)

    # ━━ Recuperar muros que el vectorizador perdió ━━━━━━━━━━━━━━━━━━━━━━━━━
    # El extractor basado en líneas a veces no convierte en polígono muros que SÍ
    # están en la segmentación. Los recuperamos para no quedarnos sin esas paredes.
    extra_walls = _recover_missing_walls(wall_polygons, wall_seg_mask, (H, W), scale=1.0)
    if extra_walls:
        # Ya son rectángulos rectos alineados a ejes: se añaden tal cual (no se
        # simplifican para no degenerar muros finos en triángulos).
        wall_polygons = wall_polygons + extra_walls

    # ━━ Escaleras (clase Barandilla/Railing de la segmentación) ━━━━━━━━━━━━
    stair_polygons = _stairs_from_seg(stair_seg_mask, (H, W), scale=1.0)
    stair_polygons = [_regularize_room_polygon(p) for p in stair_polygons]
    stair_polygons = [_simplify_polygon(p, tolerance=2.0) for p in stair_polygons]

    # ━━ Habitaciones como CELDAS cerradas por muros (voto de mayoría) ━━━━━━
    # Partimos el interior con las paredes (vectorizadas + recuperadas) Y la
    # segmentación de muros/escaleras como barrera, y asignamos a cada celda el
    # tipo por mayoría de píxeles. Así el suelo queda dividido por cuarto, no se
    # desborda y respeta muros y escaleras. Celdas sin cuarto real -> Indefinido.
    room_polygons_clean, room_types_clean = _rooms_from_wall_cells(
        wall_polygons, room_seg_2D, canvas_size=(H, W), scale=1.0,
        extra_barrier=barrier_mask,
    )
    # Fallback: si los muros no cierran ninguna celda (paredes incompletas),
    # usar los polígonos de cuarto del modelo para no entregar un plano vacío.
    if not room_polygons_clean:
        for poly, info in zip(room_polygons, room_types):
            c = info.get("class") if isinstance(info, dict) else None
            if c in REAL_ROOM_CLASSES:
                room_polygons_clean.append(poly)
                room_types_clean.append(info)
    room_polygons_clean = [_regularize_room_polygon(p) for p in room_polygons_clean]
    room_polygons_clean = [_simplify_polygon(p, tolerance=2.0) for p in room_polygons_clean]

    # ━━ Deduplicación de iconos ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    door_polygons   = _deduplicate_openings(door_polygons,   overlap_threshold=0.4)
    window_polygons = _deduplicate_openings(window_polygons, overlap_threshold=0.4)

    return room_polygons_clean, room_types_clean, wall_polygons, door_polygons, window_polygons, stair_polygons


def _calibrate_scale_from_doors(door_polygons, reference_door_cm=90.0):
    """
    Calcula un factor de escala basandose en el ancho promedio de las puertas
    detectadas. Convencion: una puerta simple mide 0.9m (90cm).
    Retorna px_to_cm (cuantos cm representa 1 pixel).
    Si no hay puertas, retorna un factor por defecto (1px = 1cm).
    """
    if not door_polygons:
        return 1.0  # Fallback: 1px = 1cm

    widths = []
    for poly in door_polygons:
        bbox = _poly_bbox(poly)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        # El lado LARGO del bbox de la puerta es la abertura (ancho real)
        # El lado corto es el espesor del muro donde esta insertada
        door_width_px = max(w, h)
        if door_width_px > 5:  # Filtrar puertas invalidas
            widths.append(door_width_px)

    if not widths:
        return 1.0

    avg_door_px = sum(widths) / len(widths)
    px_to_cm = reference_door_cm / avg_door_px
    return px_to_cm


def _wall_centerline_length(poly):
    """Calcula la longitud del eje central de un muro (lado largo del bbox)."""
    bbox = _poly_bbox(poly)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    return max(w, h)


def _wall_centerline_endpoints(poly):
    """Retorna los 2 puntos extremos del eje central del muro."""
    bbox = _poly_bbox(poly)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    cx = (bbox[0] + bbox[2]) / 2
    cy = (bbox[1] + bbox[3]) / 2
    if w >= h:
        # Muro horizontal
        return (bbox[0], cy), (bbox[2], cy)
    else:
        # Muro vertical
        return (cx, bbox[1]), (cx, bbox[3])


# =====================================================================
# Colores arquitectonicos pastel por subtipo de room
# =====================================================================
ARCH_ROOM_COLORS = {
    "Kitchen":    "#8dd3c7",  # Verde agua
    "LivingRoom": "#fdb462",  # Naranja claro
    "Bedroom":    "#fccde5",  # Rosa pastel
    "Bath":       "#80b1d3",  # Azul claro
    "Entry":      "#b3de69",  # Verde lima
    "Storage":    "#d9d9d9",  # Gris
    "Garage":     "#bc80bd",  # Violeta
    "Outdoor":    "#ccebc5",  # Verde palido
    "Undefined":  "#9e9e9e",  # Plomo (gris): cuarto cerrado por muros sin clasificar
}


def _infer_enclosed_floors(wall_polygons, room_polygons, canvas_size, px_to_cm, scale):
    """
    Detecta areas cerradas por muros que NO coinciden con rooms existentes.
    Retorna lista de dicts con info para crear suelos 'No definido'.
    """
    import cv2 as _cv2
    H, W = canvas_size
    if H <= 0 or W <= 0:
        return []

    # 1. Rasterizar muros en una mascara binaria
    wall_mask = np.zeros((H, W), dtype=np.uint8)
    for poly in wall_polygons:
        coords = np.asarray(poly, dtype=float)
        if hasattr(poly, "exterior"):
            coords = np.array(poly.exterior.coords)
        if coords.ndim == 2 and coords.shape[0] >= 3:
            pts = (coords * scale).astype(np.int32)
            _cv2.fillPoly(wall_mask, [pts], 255)

    # 2. Rasterizar rooms existentes
    room_mask = np.zeros((H, W), dtype=np.uint8)
    for poly in room_polygons:
        coords = np.asarray(poly, dtype=float)
        if hasattr(poly, "exterior"):
            coords = np.array(poly.exterior.coords)
        if coords.ndim == 2 and coords.shape[0] >= 3:
            pts = (coords * scale).astype(np.int32)
            _cv2.fillPoly(room_mask, [pts], 255)

    # 3. Invertir mascara de muros para encontrar vacios interiores
    interior = _cv2.bitwise_not(wall_mask)

    # 4. Flood-fill desde los bordes para marcar "exterior"
    flood = interior.copy()
    h, w = flood.shape
    # Crear una mascara de flood-fill con borde
    ff_mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
    _cv2.floodFill(flood, ff_mask, (0, 0), 128)

    # 5. Las areas interiores (no alcanzadas por flood-fill) son candidatas
    enclosed = (flood != 128) & (wall_mask == 0)

    # 6. Restar rooms existentes
    new_floor_mask = enclosed.astype(np.uint8) * 255
    new_floor_mask[room_mask > 0] = 0

    # 7. Extraer contornos de areas nuevas
    contours, _ = _cv2.findContours(new_floor_mask, _cv2.RETR_EXTERNAL, _cv2.CHAIN_APPROX_SIMPLE)

    inferred_floors = []
    min_area = 200  # Minimo 200 px2 para ser considerado suelo
    for cnt in contours:
        area = _cv2.contourArea(cnt)
        if area < min_area:
            continue
        # Simplificar
        eps = 0.02 * _cv2.arcLength(cnt, True)
        approx = _cv2.approxPolyDP(cnt, eps, True)
        pts = approx.reshape(-1, 2).astype(float)
        if len(pts) >= 3:
            cx = float(pts[:, 0].mean())
            cy = float(pts[:, 1].mean())
            area_m2 = area * (px_to_cm / scale) ** 2 / 10000.0  # px -> cm -> m2
            inferred_floors.append({
                "points": pts,
                "centroid": (cx, cy),
                "area_m2": area_m2,
            })

    return inferred_floors


def export_floorplan_to_rv_svg(
    svg_path: str,
    room_polygons,
    room_types,
    wall_polygons,
    door_polygons,
    window_polygons,
    stair_polygons=None,
    floor_index: int = 0,
    scale: float = 1.0,
):
    """
    Genera un SVG arquitectonico con:
    - Calibracion de escala basada en ancho de puerta (0.9m)
    - Colores pastel diferenciados por tipo de cuarto
    - Cotas de medida en cada muro (metros)
    - Area m2 en cada cuarto
    - Inferencia de suelos en areas cerradas sin room asignado
    - Regla visual de escala (1m)
    """

    # ===================== CALIBRACION DE ESCALA =====================
    px_to_cm = _calibrate_scale_from_doors(door_polygons, reference_door_cm=90.0)

    # --- DOM SVG base ---
    doc = Document()
    svg_el = doc.createElement("svg")
    svg_el.setAttribute("xmlns", "http://www.w3.org/2000/svg")
    svg_el.setAttribute("version", "1.1")
    svg_el.setAttribute("data-scale-px-to-cm", f"{px_to_cm:.4f}")
    svg_el.setAttribute("data-door-reference", "0.9m")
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

    # ===================== ROOMS CON COLORES ARQUITECTONICOS =====================
    room_color_map = COLOR_MAP_ES.get("Habitaciones", {})

    for idx, (poly, info) in enumerate(zip(room_polygons, room_types), start=1):
        cls_id = None
        if isinstance(info, dict):
            cls_id = info.get("class")

        base_group, subtype = RV_CLASS_ID_2_SVG.get(cls_id, ("Space", "Undefined"))

        # Área de la región (px² -> m² con la calibración por ancho de puerta).
        # El tipo ya viene resuelto por voto de mayoría dentro de la celda de
        # muros (_rooms_from_wall_cells); aquí solo se usa para la cota.
        area_px2 = _poly_area(poly)
        area_m2 = area_px2 * (px_to_cm ** 2) / 10000.0  # px² -> cm² -> m²

        # Color: primero intentar ARCH_ROOM_COLORS (directo por subtype),
        # luego COLOR_MAP_ES, luego default
        fill_color = ARCH_ROOM_COLORS.get(subtype, None)
        if fill_color is None:
            fill_color = "#cccccc"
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

        # --- Etiqueta del cuarto ---
        name_g = doc.createElement("g")
        name_g.setAttribute("class", "NameLabel")

        label_es = SUBTYPE_TO_ES.get(subtype, subtype)
        cx, cy = _poly_centroid(poly)

        # Nombre del cuarto
        text_el = doc.createElement("text")
        text_el.appendChild(doc.createTextNode(label_es))
        text_el.setAttribute("x", f"{cx * scale:.2f}")
        text_el.setAttribute("y", f"{cy * scale - 6:.2f}")
        text_el.setAttribute("text-anchor", "middle")
        text_el.setAttribute("font-size", "12")
        text_el.setAttribute("font-weight", "600")
        text_el.setAttribute("fill", "#222")
        name_g.appendChild(text_el)

        # --- AREA m2 debajo del nombre (area_m2 ya calculada arriba) ---
        area_text = doc.createElement("text")
        area_text.appendChild(doc.createTextNode(f"{area_m2:.1f} m\u00b2"))
        area_text.setAttribute("x", f"{cx * scale:.2f}")
        area_text.setAttribute("y", f"{cy * scale + 10:.2f}")
        area_text.setAttribute("text-anchor", "middle")
        area_text.setAttribute("font-size", "10")
        area_text.setAttribute("font-weight", "700")
        area_text.setAttribute("fill", "#075e63")
        name_g.appendChild(area_text)

        room_g.appendChild(name_g)
        floorplan_g.appendChild(room_g)

    # ===================== ESCALERAS =====================
    # Grupo "Stairs" que el parser de Unity (SVGFloorPlanParser.ProcessStairs) lee
    # como escaleras: <g class="Stairs ..."><polygon .../></g>.
    stair_fill = "#c2a878"   # madera clara
    stair_line = "#7a5c2e"
    for s_idx, poly in enumerate(stair_polygons or [], start=1):
        stair_g = doc.createElement("g")
        stair_g.setAttribute("class", "Stairs Standard")
        stair_g.setAttribute("id", f"Stairs_{s_idx}")

        # El polígono DEBE ser el primer hijo (Unity busca el primer <polygon>).
        poly_el = doc.createElement("polygon")
        poly_el.setAttribute("points", _poly_points_to_str(poly, scale=scale))
        poly_el.setAttribute("fill", stair_fill)
        poly_el.setAttribute("stroke", stair_line)
        poly_el.setAttribute("stroke-width", "1")
        stair_g.appendChild(poly_el)

        # Escalones (solo decorativo en el SVG; Unity ignora estas líneas).
        bx1, by1, bx2, by2 = _poly_bbox(poly)
        bw, bh = bx2 - bx1, by2 - by1
        n_steps = 6
        for st in range(1, n_steps):
            line_el = doc.createElement("line")
            if bw >= bh:  # tramo horizontal -> escalones verticales
                sx = (bx1 + bw * st / n_steps) * scale
                line_el.setAttribute("x1", f"{sx:.2f}"); line_el.setAttribute("y1", f"{by1 * scale:.2f}")
                line_el.setAttribute("x2", f"{sx:.2f}"); line_el.setAttribute("y2", f"{by2 * scale:.2f}")
            else:         # tramo vertical -> escalones horizontales
                sy = (by1 + bh * st / n_steps) * scale
                line_el.setAttribute("x1", f"{bx1 * scale:.2f}"); line_el.setAttribute("y1", f"{sy:.2f}")
                line_el.setAttribute("x2", f"{bx2 * scale:.2f}"); line_el.setAttribute("y2", f"{sy:.2f}")
            line_el.setAttribute("stroke", stair_line)
            line_el.setAttribute("stroke-width", "0.7")
            stair_g.appendChild(line_el)

        # Etiqueta "Escalera"
        s_cx, s_cy = _poly_centroid(poly)
        s_lbl = doc.createElement("text")
        s_lbl.appendChild(doc.createTextNode("Escalera"))
        s_lbl.setAttribute("x", f"{s_cx * scale:.2f}")
        s_lbl.setAttribute("y", f"{s_cy * scale:.2f}")
        s_lbl.setAttribute("text-anchor", "middle")
        s_lbl.setAttribute("font-size", "10")
        s_lbl.setAttribute("font-weight", "600")
        s_lbl.setAttribute("fill", "#5a3e1b")
        stair_g.appendChild(s_lbl)

        floorplan_g.appendChild(stair_g)

    # ===================== MUROS CON COTAS =====================
    wall_groups = []
    wall_bboxes = []
    dimensions_g = doc.createElement("g")
    dimensions_g.setAttribute("class", "Dimensions")
    dimensions_g.setAttribute("id", "WallDimensions")

    for idx, poly in enumerate(wall_polygons, start=1):
        css_class = "Wall StructuralWall"
        wall_g = doc.createElement("g")
        wall_g.setAttribute("class", css_class)
        wall_g.setAttribute("id", f"Wall_{idx}")

        poly_el = doc.createElement("polygon")
        poly_el.setAttribute("points", _poly_points_to_str(poly, scale=scale))
        poly_el.setAttribute("fill", "#333333")
        poly_el.setAttribute("stroke", "none")
        wall_g.appendChild(poly_el)

        floorplan_g.appendChild(wall_g)
        wall_groups.append(wall_g)
        wall_bboxes.append(_poly_bbox(poly))

        # --- Cota de medida ---
        wall_len_px = _wall_centerline_length(poly)
        wall_len_m = wall_len_px * px_to_cm / 100.0
        if wall_len_m >= 0.3:  # Solo mostrar cotas de muros >= 30cm
            (x1, y1), (x2, y2) = _wall_centerline_endpoints(poly)
            mid_x = (x1 + x2) / 2 * scale
            mid_y = (y1 + y2) / 2 * scale

            # Offset perpendicular al muro para el texto
            dx = (x2 - x1)
            dy = (y2 - y1)
            length = max(np.hypot(dx, dy), 1e-6)
            offset = 8
            nx = -dy / length * offset
            ny = dx / length * offset

            # Angulo del texto
            angle = np.degrees(np.arctan2(dy, dx))
            if angle > 90 or angle < -90:
                angle += 180

            # Fondo del texto
            bg_rect = doc.createElement("rect")
            bg_rect.setAttribute("x", f"{mid_x + nx - 18:.2f}")
            bg_rect.setAttribute("y", f"{mid_y + ny - 6:.2f}")
            bg_rect.setAttribute("width", "36")
            bg_rect.setAttribute("height", "12")
            bg_rect.setAttribute("rx", "3")
            bg_rect.setAttribute("fill", "white")
            bg_rect.setAttribute("fill-opacity", "0.85")
            bg_rect.setAttribute("transform", f"rotate({angle:.1f}, {mid_x + nx:.2f}, {mid_y + ny:.2f})")
            dimensions_g.appendChild(bg_rect)

            # Texto de la cota
            dim_text = doc.createElement("text")
            dim_text.appendChild(doc.createTextNode(f"{wall_len_m:.2f}m"))
            dim_text.setAttribute("x", f"{mid_x + nx:.2f}")
            dim_text.setAttribute("y", f"{mid_y + ny + 1:.2f}")
            dim_text.setAttribute("text-anchor", "middle")
            dim_text.setAttribute("dominant-baseline", "middle")
            dim_text.setAttribute("font-size", "7")
            dim_text.setAttribute("font-weight", "600")
            dim_text.setAttribute("fill", "#075e63")
            dim_text.setAttribute("transform", f"rotate({angle:.1f}, {mid_x + nx:.2f}, {mid_y + ny:.2f})")
            dimensions_g.appendChild(dim_text)

    floorplan_g.appendChild(dimensions_g)

    # ===================== ASIGNACION PUERTAS/VENTANAS A MUROS =====================
    def _assign_opening_to_wall(open_poly):
        if not wall_groups:
            return None
        cx, cy = _poly_centroid(open_poly)
        best_idx = None
        best_dist = float("inf")
        for idx, bbox in enumerate(wall_bboxes):
            x1, y1, x2, y2 = bbox
            margin = 5.0
            if (x1 - margin) <= cx <= (x2 + margin) and (y1 - margin) <= cy <= (y2 + margin):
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
            continue
        door_g = doc.createElement("g")
        door_g.setAttribute("class", "Door Single")
        door_g.setAttribute("id", f"Door_{wall_idx+1}_{idx}")

        poly_el = doc.createElement("polygon")
        poly_el.setAttribute("points", _poly_points_to_str(poly, scale=scale))
        poly_el.setAttribute("fill", door_color)
        door_g.appendChild(poly_el)

        # Etiqueta de ancho de puerta
        door_bbox = _poly_bbox(poly)
        door_w_m = min(door_bbox[2] - door_bbox[0], door_bbox[3] - door_bbox[1]) * px_to_cm / 100.0
        d_cx, d_cy = _poly_centroid(poly)
        door_label = doc.createElement("text")
        door_label.appendChild(doc.createTextNode(f"{door_w_m:.2f}m"))
        door_label.setAttribute("x", f"{d_cx * scale:.2f}")
        door_label.setAttribute("y", f"{d_cy * scale - 5:.2f}")
        door_label.setAttribute("text-anchor", "middle")
        door_label.setAttribute("font-size", "6")
        door_label.setAttribute("fill", "#8B4513")
        door_g.appendChild(door_label)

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

    # ===================== INFERENCIA DE SUELOS CERRADOS =====================
    all_polys = room_polygons + wall_polygons + door_polygons + window_polygons + list(stair_polygons or [])
    if all_polys:
        min_x, min_y = float('inf'), float('inf')
        max_x, max_y = float('-inf'), float('-inf')
        for p in all_polys:
            min_x_p, min_y_p, max_x_p, max_y_p = _poly_bbox(p)
            min_x = min(min_x, min_x_p)
            min_y = min(min_y, min_y_p)
            max_x = max(max_x, max_x_p)
            max_y = max(max_y, max_y_p)

        canvas_w = int((max_x - min_x) * scale) + 60
        canvas_h = int((max_y - min_y) * scale) + 60

        try:
            # Desactivado: cada celda cerrada por muros ya se genera como
            # habitación (con su tipo o 'Indefinido' en plomo) en
            # get_polygon_data_for_rv / _rooms_from_wall_cells.
            inferred = []
            undef_color = ARCH_ROOM_COLORS.get("Undefined", "#ffffb3")
            for fi, floor_info in enumerate(inferred, start=1):
                floor_g_inf = doc.createElement("g")
                floor_g_inf.setAttribute("class", "Space Undefined")
                floor_g_inf.setAttribute("id", f"InferredFloor_{fi}")

                pts = floor_info["points"]
                pts_str = " ".join([f"{x:.2f},{y:.2f}" for x, y in pts])
                poly_el = doc.createElement("polygon")
                poly_el.setAttribute("points", pts_str)
                poly_el.setAttribute("fill", undef_color)
                poly_el.setAttribute("fill-opacity", "0.5")
                poly_el.setAttribute("stroke", "#999")
                poly_el.setAttribute("stroke-width", "0.5")
                poly_el.setAttribute("stroke-dasharray", "4 2")
                floor_g_inf.appendChild(poly_el)

                # Etiqueta "No definido"
                t_cx, t_cy = floor_info["centroid"]
                lbl = doc.createElement("text")
                lbl.appendChild(doc.createTextNode("No definido"))
                lbl.setAttribute("x", f"{t_cx:.2f}")
                lbl.setAttribute("y", f"{t_cy - 5:.2f}")
                lbl.setAttribute("text-anchor", "middle")
                lbl.setAttribute("font-size", "9")
                lbl.setAttribute("font-style", "italic")
                lbl.setAttribute("fill", "#666")
                floor_g_inf.appendChild(lbl)

                # Area
                area_lbl = doc.createElement("text")
                area_lbl.appendChild(doc.createTextNode(f"{floor_info['area_m2']:.1f} m\u00b2"))
                area_lbl.setAttribute("x", f"{t_cx:.2f}")
                area_lbl.setAttribute("y", f"{t_cy + 7:.2f}")
                area_lbl.setAttribute("text-anchor", "middle")
                area_lbl.setAttribute("font-size", "8")
                area_lbl.setAttribute("font-weight", "700")
                area_lbl.setAttribute("fill", "#075e63")
                floor_g_inf.appendChild(area_lbl)

                floorplan_g.appendChild(floor_g_inf)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("Inferencia de suelos fallo: %s", e)

        # ===================== VIEWBOX =====================
        width = (max_x - min_x) * scale
        height = (max_y - min_y) * scale
        margin = 30
        vx = (min_x * scale) - margin
        vy = (min_y * scale) - margin
        vw = width + (margin * 2)
        vh = height + (margin * 2) + 25  # Extra para la regla

        svg_el.setAttribute("viewBox", f"{vx:.2f} {vy:.2f} {vw:.2f} {vh:.2f}")
        svg_el.setAttribute("width", f"{vw:.2f}")
        svg_el.setAttribute("height", f"{vh:.2f}")

        # ===================== REGLA DE ESCALA (1m) =====================
        scale_bar_g = doc.createElement("g")
        scale_bar_g.setAttribute("class", "ScaleBar")
        scale_bar_g.setAttribute("id", "ScaleBar")

        one_meter_px = (100.0 / px_to_cm) * scale  # 1m = 100cm / px_to_cm
        bar_x = vx + 15
        bar_y = vy + vh - 15

        # Linea principal
        bar_line = doc.createElement("line")
        bar_line.setAttribute("x1", f"{bar_x:.2f}")
        bar_line.setAttribute("y1", f"{bar_y:.2f}")
        bar_line.setAttribute("x2", f"{bar_x + one_meter_px:.2f}")
        bar_line.setAttribute("y2", f"{bar_y:.2f}")
        bar_line.setAttribute("stroke", "#333")
        bar_line.setAttribute("stroke-width", "2")
        scale_bar_g.appendChild(bar_line)

        # Tick izquierdo
        tick_l = doc.createElement("line")
        tick_l.setAttribute("x1", f"{bar_x:.2f}")
        tick_l.setAttribute("y1", f"{bar_y - 4:.2f}")
        tick_l.setAttribute("x2", f"{bar_x:.2f}")
        tick_l.setAttribute("y2", f"{bar_y + 4:.2f}")
        tick_l.setAttribute("stroke", "#333")
        tick_l.setAttribute("stroke-width", "1.5")
        scale_bar_g.appendChild(tick_l)

        # Tick derecho
        tick_r = doc.createElement("line")
        tick_r.setAttribute("x1", f"{bar_x + one_meter_px:.2f}")
        tick_r.setAttribute("y1", f"{bar_y - 4:.2f}")
        tick_r.setAttribute("x2", f"{bar_x + one_meter_px:.2f}")
        tick_r.setAttribute("y2", f"{bar_y + 4:.2f}")
        tick_r.setAttribute("stroke", "#333")
        tick_r.setAttribute("stroke-width", "1.5")
        scale_bar_g.appendChild(tick_r)

        # Etiqueta "1 m"
        bar_label = doc.createElement("text")
        bar_label.appendChild(doc.createTextNode("1 m"))
        bar_label.setAttribute("x", f"{bar_x + one_meter_px / 2:.2f}")
        bar_label.setAttribute("y", f"{bar_y - 6:.2f}")
        bar_label.setAttribute("text-anchor", "middle")
        bar_label.setAttribute("font-size", "8")
        bar_label.setAttribute("font-weight", "bold")
        bar_label.setAttribute("fill", "#333")
        scale_bar_g.appendChild(bar_label)

        # Texto de escala
        scale_info = doc.createElement("text")
        scale_info.appendChild(doc.createTextNode(f"Escala: 1px = {px_to_cm:.2f}cm (ref: puerta=0.9m)"))
        scale_info.setAttribute("x", f"{bar_x:.2f}")
        scale_info.setAttribute("y", f"{bar_y + 12:.2f}")
        scale_info.setAttribute("font-size", "6")
        scale_info.setAttribute("fill", "#888")
        scale_bar_g.appendChild(scale_info)

        svg_el.appendChild(scale_bar_g)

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
                    stair_polygons,
                ) = get_polygon_data_for_rv(self.postprocessor, prediction, th=0.18)

                export_floorplan_to_rv_svg(
                    out_path,
                    room_polygons=room_polygons,
                    room_types=room_types,
                    wall_polygons=wall_polygons,
                    door_polygons=door_polygons,
                    window_polygons=window_polygons,
                    stair_polygons=stair_polygons,
                    floor_index=0,
                    scale=1.0,
                )
            else:
                print(f"Tipo de exportación no válido: {export_type}")
                return None

            # Leyenda NO se incrusta en el SVG \u2013 se genera externamente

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
    project_id=None,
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

    # 1. Resolver Project.
    # Preferir el id exacto (lo crea el llamador) para NO crear duplicados ni
    # romper con "get() returned more than one Project" cuando hay nombres
    # repetidos. Solo como último recurso se busca/crea por nombre.
    project = None
    if project_id:
        project = Project.objects.filter(id=project_id).first()
    if project is None:
        project = Project.objects.filter(name=project_name).first()
    if project is None:
        project = Project.objects.create(
            name=project_name,
            client=client_name,
            created_by=created_by_user_id,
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
    # --- Redimensionar imagen si es demasiado grande para la GPU ---
    MAX_INFERENCE_SIZE = 512  # Maximo 512x512 para evitar CUDA OOM
    resized_path = image_file_path
    try:
        with Image.open(image_file_path) as im:
            orig_w, orig_h = im.size
            if max(orig_w, orig_h) > MAX_INFERENCE_SIZE:
                ratio = MAX_INFERENCE_SIZE / max(orig_w, orig_h)
                new_w = int(orig_w * ratio)
                new_h = int(orig_h * ratio)
                im_resized = im.resize((new_w, new_h), Image.LANCZOS)
                resized_path = image_file_path.rsplit(".", 1)[0] + "_reduced.png"
                im_resized.save(resized_path)
                print(f"Imagen redimensionada para inferencia: {orig_w}x{orig_h} -> {new_w}x{new_h}")
    except Exception as e:
        print(f"Advertencia: no se pudo redimensionar la imagen: {e}")

    # Liberar memoria GPU antes de inferir
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    postprocessor = FloorplanPostprocessor(model_path, thresh=thresh)

    prediction = None
    tried = []

    # intento 1: preprocess_single_image + predict
    try:
        tried.append("preprocess_single_image+predict")
        image_tensor = postprocessor.preprocess_single_image(resized_path)
        image_tensor = image_tensor.to(postprocessor.device)
        prediction = postprocessor.predict(image_tensor)
    except AttributeError:
        pass
    except RuntimeError as cuda_err:
        if "out of memory" in str(cuda_err).lower():
            print(f"CUDA OOM en intento 1, limpiando cache...")
            torch.cuda.empty_cache()
        else:
            raise

    # intento 2: predict_from_path
    if prediction is None:
        try:
            tried.append("predict_from_path")
            prediction = postprocessor.predict_from_path(resized_path)
        except AttributeError:
            pass
        except RuntimeError as cuda_err:
            if "out of memory" in str(cuda_err).lower():
                print(f"CUDA OOM en intento 2, limpiando cache...")
                torch.cuda.empty_cache()
            else:
                raise

    # intento 3: fallback manual
    if prediction is None:
        try:
            tried.append("fallback_basic_tensor+predict")
            image_tensor = _basic_load_image_as_tensor(resized_path, postprocessor.device)
            prediction = postprocessor.predict(image_tensor)
        except RuntimeError as cuda_err:
            if "out of memory" in str(cuda_err).lower():
                print(f"CUDA OOM en intento 3, intentando en CPU...")
                torch.cuda.empty_cache()
                # Fallback a CPU
                try:
                    postprocessor.device = torch.device("cpu")
                    postprocessor.model = postprocessor.model.cpu()
                    image_tensor = _basic_load_image_as_tensor(resized_path, torch.device("cpu"))
                    prediction = postprocessor.predict(image_tensor)
                    tried.append("cpu_fallback")
                except Exception as cpu_err:
                    print(f"CPU fallback tambien fallo: {cpu_err}")
            else:
                raise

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
            stair_polygons,
        ) = get_polygon_data_for_rv(postprocessor, prediction, th=0.18)

        export_floorplan_to_rv_svg(
            svg_path,
            room_polygons=room_polygons,
            room_types=room_types,
            wall_polygons=wall_polygons,
            door_polygons=door_polygons,
            window_polygons=window_polygons,
            stair_polygons=stair_polygons,
            floor_index=0,
            scale=1.0,
        )
    else:
        segmentation_to_svg(pol_room_seg, pol_icon_seg, svg_path)

    # Leyenda NO se incrusta en el SVG \u2013 se genera externamente

    # Convertir a ruta relativa para que Django sirva correctamente via /media/
    try:
        from django.conf import settings as django_settings
        rel_svg_path = os.path.relpath(svg_path, django_settings.MEDIA_ROOT).replace("\\", "/")
    except Exception:
        rel_svg_path = os.path.basename(svg_path)

    svg_asset = Asset.objects.create(
        project_id=project.id,
        kind="svg",
        path=rel_svg_path,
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
