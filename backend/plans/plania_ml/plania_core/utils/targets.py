# plania_core/utils/targets.py
from __future__ import annotations
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
import cv2
from pathlib import Path
def raster_scale_and_shift(x, y, scale, tx, ty):
    return x * scale + tx, y * scale + ty

def _iter_elems(root, tag):
    for el in root.iter():
        if el.tag.endswith(tag):
            yield el

def _read_svg(path: Path) -> ET.ElementTree:
    return ET.parse(str(path))

def _extract_wall_segments(tree: ET.ElementTree):
    """Extrae segmentos de muro: <line> bajo grupos 'Wall' o elementos con class='Wall'."""
    lines = []
    root = tree.getroot()
    for el in _iter_elems(root, "line"):
        cls = el.attrib.get("class","") + " " + el.attrib.get("id","")
        parent = el.getparent() if hasattr(el, "getparent") else None
        if "Wall" in cls:
            x1 = float(el.attrib.get("x1","0")); y1 = float(el.attrib.get("y1","0"))
            x2 = float(el.attrib.get("x2","0")); y2 = float(el.attrib.get("y2","0"))
            lines.append(((x1,y1),(x2,y2)))
    # fallback: líneas dentro de un grupo id/class 'Wall'
    # (si tu SVG usa <polygon> para muros, tendrás que adaptar)
    return lines

def wall_mask_from_svg(svg_path: Path, H: int, W: int, scale: float, tx: float, ty: float, thickness: int=3):
    """Rasteriza muros a una máscara binaria (H, W)."""
    tree = _read_svg(svg_path)
    segs = _extract_wall_segments(tree)
    mask = np.zeros((H, W), dtype=np.uint8)
    for (x1,y1),(x2,y2) in segs:
        X1,Y1 = raster_scale_and_shift(x1,y1,scale,tx,ty)
        X2,Y2 = raster_scale_and_shift(x2,y2,scale,tx,ty)
        cv2.line(mask, (int(round(X1)), int(round(Y1))), (int(round(X2)), int(round(Y2))), color=1, thickness=thickness, lineType=cv2.LINE_AA)
    return mask

def joints_heatmap_from_walls(svg_path: Path, H: int, W: int, scale: float, tx: float, ty: float, sigma: float=2.0, peak_radius: int=2):
    """Crea un heatmap (H,W) detectando intersecciones de segmentos de muro."""
    tree = _read_svg(svg_path)
    segs = _extract_wall_segments(tree)

    def inter(a, b, c, d):
        # intersección de segmentos (x1,y1)-(x2,y2) y (x3,y3)-(x4,y4)
        # retorna punto o None
        import math
        x1,y1=a; x2,y2=b; x3,y3=c; x4,y4=d
        den = (x1-x2)*(y3-y4)-(y1-y2)*(x3-x4)
        if abs(den) < 1e-9: return None
        px = ((x1*y2-y1*x2)*(x3-x4)-(x1-x2)*(x3*y4-y3*x4))/den
        py = ((x1*y2-y1*x2)*(y3-y4)-(y1-y2)*(x3*y4-y3*x4))/den
        # chequeo de caja
        if (min(x1,x2)-1e-6 <= px <= max(x1,x2)+1e-6 and
            min(y1,y2)-1e-6 <= py <= max(y1,y2)+1e-6 and
            min(x3,x4)-1e-6 <= px <= max(x3,x4)+1e-6 and
            min(y3,y4)-1e-6 <= py <= max(y3,y4)+1e-6):
            return (px,py)
        return None

    pts = []
    n = len(segs)
    for i in range(n):
        for j in range(i+1, n):
            p = inter(segs[i][0], segs[i][1], segs[j][0], segs[j][1])
            if p is not None:
                pts.append(p)

    hm = np.zeros((H,W), dtype=np.float32)
    if sigma <= 0.0 or not pts:
        return hm

    # dibuja una gaussiana por punto
    from math import exp
    rad = max(1, int(round(3*sigma)))
    yy, xx = np.mgrid[-rad:rad+1, -rad:rad+1]
    g = np.exp(-(xx**2 + yy**2)/(2*sigma*sigma))
    g = g / g.max()

    for (x,y) in pts:
        X,Y = raster_scale_and_shift(x,y,scale,tx,ty)
        xi, yi = int(round(X)), int(round(Y))
        if 0<=yi<H and 0<=xi<W:
            x0 = max(0, xi-rad); x1 = min(W, xi+rad+1)
            y0 = max(0, yi-rad); y1 = min(H, yi+rad+1)
            gx0 = rad-(xi - x0); gx1 = rad+(x1 - xi)
            gy0 = rad-(yi - y0); gy1 = rad+(y1 - yi)
            hm[y0:y1, x0:x1] = np.maximum(hm[y0:y1, x0:x1], g[gy0:gy1, gx0:gx1])

    # opcional: reforzar pico central
    if peak_radius > 0:
        for (x,y) in pts:
            X,Y = raster_scale_and_shift(x,y,scale,tx,ty)
            cv2.circle(hm, (int(round(X)), int(round(Y))), peak_radius, 1.0, -1, lineType=cv2.LINE_AA)

    return hm

def extract_line_segments(svg_path: Path, class_token: str):
    """
    Lee <line> cuyo class/id contenga class_token (p.ej., 'Door' o 'Window').
    Devuelve lista [((x1,y1),(x2,y2)), ...] en coords SVG.
    """
    tree = ET.parse(str(svg_path))
    root = tree.getroot()
    segs=[]
    for el in _iter_elems(root, "line"):
        cls = (el.attrib.get("class","") + " " + el.attrib.get("id","")).lower()
        if class_token.lower() in cls:
            x1=float(el.attrib.get("x1","0")); y1=float(el.attrib.get("y1","0"))
            x2=float(el.attrib.get("x2","0")); y2=float(el.attrib.get("y2","0"))
            segs.append(((x1,y1),(x2,y2)))
    return segs

def line_heatmap_from_segments(segs_svg, H, W, scale, tx, ty, sigma=1.5, thickness=2):
    """
    Dibuja líneas suavizadas como probabilidad en [0,1] sobre (H,W).
    """
    hm = np.zeros((H,W), dtype=np.float32)
    tmp = np.zeros((H,W), dtype=np.uint8)
    for (x1,y1),(x2,y2) in segs_svg:
        X1 = int(round(x1*scale + tx)); Y1 = int(round(y1*scale + ty))
        X2 = int(round(x2*scale + tx)); Y2 = int(round(y2*scale + ty))
        cv2.line(tmp, (X1,Y1), (X2,Y2), color=255, thickness=thickness, lineType=cv2.LINE_AA)

    if sigma <= 0:
        hm = (tmp>0).astype(np.float32)
        return hm

    k = int(max(1, round(3*sigma))*2+1)
    hm = cv2.GaussianBlur((tmp>0).astype(np.float32), (k,k), sigmaX=sigma, sigmaY=sigma)
    hm = (hm - hm.min()) / (hm.max() - hm.min() + 1e-6)
    return hm