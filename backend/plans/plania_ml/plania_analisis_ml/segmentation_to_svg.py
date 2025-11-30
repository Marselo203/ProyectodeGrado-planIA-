# plania_analisis_ml/segmentation_to_svg.py
import numpy as np
import svgwrite
import os

try:
    import cv2  # pip install opencv-python
except ImportError as e:
    raise ImportError("Falta opencv-python. Instala con: pip install opencv-python") from e


def _to_numpy(arr):
    """Acepta numpy o torch tensor (CPU/CUDA) y devuelve np.ndarray 2D de enteros (clases)."""
    if arr is None:
        return None
    # torch.Tensor?
    if hasattr(arr, "detach"):
        arr = arr.detach().cpu().numpy()
    arr = np.asarray(arr)

    # Si viene como one-hot o logits: (C,H,W) o (H,W,C) -> mapa de clases
    if arr.ndim == 3:
        # Elegimos el eje de canales
        if arr.shape[0] <= 32 and arr.shape[0] != arr.shape[1]:
            arr = arr.argmax(axis=0)
        else:
            arr = arr.argmax(axis=-1)
    elif arr.ndim != 2:
        raise ValueError(f"Se esperaba un array 2D o 3D, recibido shape={arr.shape}")
    return arr.astype(np.int32)


ROOM_COLORS = {
    0: '#DCDCDC',  # Background
    1: '#b3de69',  # Outdoor
    2: '#000000',  # Wall
    3: '#8dd3c7',  # Kitchen
    4: '#fdb462',  # Living Room
    5: '#fccde5',  # Bed Room
    6: '#80b1d3',  # Bath
    7: '#808080',  # Entry
    8: '#fb8072',  # Railing
    9: '#696969',  # Storage
    10: '#577a4d', # Garage
    11: '#ffffb3'  # Undefined
}

ICON_COLORS = {
    0: '#DCDCDC',  # No Icon
    1: '#8dd3c7',  # Window
    2: '#b15928',  # Door
    3: '#fdb462',  # Closet
    4: '#ffff99',  # Electrical Appliance
    5: '#fccde5',  # Toilet
    6: '#80b1d3',  # Sink
    7: '#808080',  # Sauna Bench
    8: '#fb8072',  # Fire Place
    9: '#696969',  # Bathtub
    10:'#577a4d'   # Chimney
}


def _draw_layer_from_mask(dwg, mask, color, fill_opacity=0.7,
                          simplify_eps_px=1.5, min_area_px=16, group_id=None):
    """Extrae contornos exteriores del mask (bool/0-1) y los dibuja como polígonos SVG."""
    if mask.dtype != np.uint8:
        mask = (mask.astype(np.uint8) > 0).astype(np.uint8)

    # Contornos exteriores (ignoramos agujeros: RETr_EXTERNAL)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    grp = dwg.g(id=group_id) if group_id else dwg.g()
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area_px:
            continue
        if simplify_eps_px and simplify_eps_px > 0:
            cnt = cv2.approxPolyDP(cnt, epsilon=float(simplify_eps_px), closed=True)

        # cv2 entrega (N,1,2) -> lista de (x,y)
        pts = [(int(p[0][0]), int(p[0][1])) for p in cnt]
        if len(pts) >= 3:
            poly = dwg.polygon(points=pts, fill=color, stroke='none', fill_opacity=fill_opacity)
            grp.add(poly)
    dwg.add(grp)


def segmentation_to_svg(rooms_pred, icons_pred, output_path,
                        simplify_eps_px=1.5, crop_to_content=False):
    """
    Convierte segmentaciones a SVG usando polígonos (mucho más liviano y rápido).
    - rooms_pred: mapa de clases (H,W) o (C,H,W)
    - icons_pred: mapa de clases (H,W) o (C,H,W) (opcional)
    """
    rooms = _to_numpy(rooms_pred)
    icons = _to_numpy(icons_pred) if icons_pred is not None else None

    if icons is not None and icons.shape != rooms.shape:
        raise ValueError(f"rooms_pred e icons_pred deben tener el mismo tamaño. "
                         f"rooms={rooms.shape}, icons={icons.shape}")

    H, W = rooms.shape

    # Calcular viewBox (opcionalmente recortado al contenido)
    if crop_to_content:
        content_mask = (rooms > 0) | ((icons > 0) if icons is not None else False)
        ys, xs = np.where(content_mask)
        if len(xs) > 0:
            x0, x1 = xs.min(), xs.max()
            y0, y1 = ys.min(), ys.max()
            vb = (int(x0), int(y0), int(x1 - x0 + 1), int(y1 - y0 + 1))
        else:
            vb = (0, 0, W, H)
    else:
        vb = (0, 0, W, H)

    # Documento SVG con tamaño REAL de la imagen
    dwg = svgwrite.Drawing(
        output_path,
        size=(f"{W}px", f"{H}px"),
        profile="tiny",
        viewBox="{} {} {} {}".format(*vb)
    )

    # Fondo
    dwg.add(dwg.rect(insert=(0, 0), size=(f"{W}px", f"{H}px"), fill="white"))

    # ----- Rooms por clase -> polígonos
    for cls in np.unique(rooms):
        if cls == 0:  # background
            continue
        mask = (rooms == int(cls))
        color = ROOM_COLORS.get(int(cls), "#cccccc")
        _draw_layer_from_mask(
            dwg, mask, color,
            fill_opacity=0.7,
            simplify_eps_px=simplify_eps_px,
            min_area_px=16,
            group_id=f"room_{int(cls)}"
        )

    # ----- Icons por clase -> polígonos (encima)
    if icons is not None:
        for cls in np.unique(icons):
            if cls == 0:
                continue
            mask = (icons == int(cls))
            color = ICON_COLORS.get(int(cls), "#999999")
            _draw_layer_from_mask(
                dwg, mask, color,
                fill_opacity=0.9,
                simplify_eps_px=max(1.0, simplify_eps_px * 0.6),
                min_area_px=4,
                group_id=f"icon_{int(cls)}"
            )

    # Guardar
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    dwg.save()
    print(f"SVG guardado en: {output_path}")


def create_svg_legend(output_path):
    """(sin cambios) Crea una leyenda simple para rooms/icons."""
    import svgwrite
    dwg = svgwrite.Drawing(output_path, size=('300px', '500px'), profile='tiny')

    room_names = [
        "Background", "Outdoor", "Wall", "Kitchen", "Living Room",
        "Bed Room", "Bath", "Entry", "Railing", "Storage", "Garage", "Undefined"
    ]
    icon_names = [
        "No Icon", "Window", "Door", "Closet", "Electrical Appliance",
        "Toilet", "Sink", "Sauna Bench", "Fire Place", "Bathtub", "Chimney"
    ]

    dwg.add(dwg.text('Leyenda - Rooms', insert=(10, 20), fill='black', font_size='14px'))
    y = 40
    for cid, name in enumerate(room_names):
        color = ROOM_COLORS.get(cid)
        if color is None: continue
        dwg.add(dwg.rect(insert=(10, y), size=(15, 15), fill=color))
        dwg.add(dwg.text(name, insert=(30, y + 12), fill='black', font_size='12px'))
        y += 20

    y += 20
    dwg.add(dwg.text('Leyenda - Icons', insert=(10, y), fill='black', font_size='14px'))
    y += 20
    for cid, name in enumerate(icon_names):
        color = ICON_COLORS.get(cid)
        if color is None: continue
        dwg.add(dwg.rect(insert=(10, y), size=(15, 15), fill=color))
        dwg.add(dwg.text(name, insert=(30, y + 12), fill='black', font_size='12px'))
        y += 20

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    dwg.save()
    print(f"Leyenda SVG guardada en: {output_path}")
