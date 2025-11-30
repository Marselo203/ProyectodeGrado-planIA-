# plania_core/geometry/rasterize.py
from __future__ import annotations
from typing import Tuple, List
import numpy as np
import cv2
from xml.dom import minidom

def extract_canvas_size(svg_path: str) -> Tuple[int, int]:
    doc = minidom.parse(svg_path)
    svg = doc.getElementsByTagName("svg")[0]
    w = int(float(svg.getAttribute("width") or 1024))
    h = int(float(svg.getAttribute("height") or 1024))
    doc.unlink()
    return w, h

def rasterize_polygons_from_group(svg_path: str, group_id: str, out_h: int, out_w: int) -> np.ndarray:
    """
    Lee <g id="group_id"> y rasteriza sus <polygon points="..."> a una máscara binaria.
    """
    doc = minidom.parse(svg_path)
    mask = np.zeros((out_h, out_w), dtype=np.uint8)
    for g in doc.getElementsByTagName("g"):
        if g.getAttribute("id") != group_id:
            continue
        for poly in g.getElementsByTagName("polygon"):
            points_attr = poly.getAttribute("points").strip()
            if not points_attr:
                continue
            pts = []
            for pair in points_attr.split():
                x, y = pair.split(",")
                pts.append([float(x), float(y)])
            pts = np.array(pts, dtype=np.float32)
            # Escala si el SVG original no coincide con out_w/out_h
            # (aquí asumimos mismo tamaño; si no, agregamos scale factors)
            cv2.fillPoly(mask, [pts.astype(np.int32)], 255)
    doc.unlink()
    return mask

def resize_keep_aspect(img: np.ndarray, size: int, pad_multiple: int = 32) -> np.ndarray:
    h, w = img.shape[:2]
    scale = size / max(h, w)
    nh, nw = int(round(h * scale)), int(round(w * scale))
    img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    pad_h = (pad_multiple - nh % pad_multiple) % pad_multiple
    pad_w = (pad_multiple - nw % pad_multiple) % pad_multiple
    img = cv2.copyMakeBorder(img, 0, pad_h, 0, pad_w, cv2.BORDER_CONSTANT, value=0)
    return img
