# plania_core/geometry/svg_joints.py
from __future__ import annotations
import numpy as np, cv2
import xml.etree.ElementTree as ET
from typing import Iterable, Tuple, List
from .svg_walls import rasterize_walls_from_svg

try:
    import cv2.ximgproc as _xip
    _HAS_XIMGPROC = True
except Exception:
    _HAS_XIMGPROC = False

def _thin01(img01: np.ndarray) -> np.ndarray:
    img01 = (img01 > 0).astype(np.uint8)
    if _HAS_XIMGPROC:
        return (_xip.thinning(img01) > 0).astype(np.uint8)
    try:
        from skimage.morphology import skeletonize
        return skeletonize(img01 > 0).astype(np.uint8)
    except Exception:
        pass
    # Fallback morfológico
    skel = np.zeros_like(img01, np.uint8)
    element = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    work = img01.copy()
    while True:
        eroded = cv2.erode(work, element)
        temp = cv2.dilate(eroded, element)
        temp = cv2.subtract(work, temp)
        skel = cv2.bitwise_or(skel, temp)
        work = eroded
        if cv2.countNonZero(work) == 0:
            break
    return (skel > 0).astype(np.uint8)

def _shift(img: np.ndarray, dy: int, dx: int) -> np.ndarray:
    H, W = img.shape[:2]
    out = np.zeros_like(img)
    y0 = max(0, dy); y1 = H + min(0, dy)
    x0 = max(0, dx); x1 = W + min(0, dx)
    out[y0:y1, x0:x1] = img[y0 - dy : y1 - dy, x0 - dx : x1 - dx]
    return out

def detect_junctions_from_svg(
    svg_path: str,
    H: int,
    W: int,
    eps_merge_px: float = 4.0,
    ang_tol_deg: float = 22.5,   # reservado por compatibilidad
    min_neighbors_for_junction: int = 3
) -> list[tuple[int, int]]:
    """
    1) Rasteriza muros
    2) Thinning
    3) Juntas por ramificación (>=3 vecinos)  **y** esquinas (grado==2 no colineares)
    4) Agrupa puntos cercanos (eps_merge_px)
    """
    wall_mask = rasterize_walls_from_svg(svg_path, H=H, W=W)
    bw = (wall_mask > 0).astype(np.uint8)
    if int(bw.sum()) == 0:
        return []

    sk = _thin01(bw)

    # vecinos 8-conectados
    kernel = np.array([[1,1,1],[1,0,1],[1,1,1]], np.uint8)
    nb = cv2.filter2D(sk, cv2.CV_16S, kernel, borderType=cv2.BORDER_CONSTANT)

    # juntas tipo T/+ (ramificación)
    j_branch = ((sk > 0) & (nb >= int(min_neighbors_for_junction))).astype(np.uint8)

    # esquinas (grado==2, no colineares)
    N  = _shift(sk, -1,  0);  S  = _shift(sk,  1,  0)
    E  = _shift(sk,  0,  1);  W_ = _shift(sk,  0, -1)
    NE = _shift(sk, -1,  1);  SW = _shift(sk,  1, -1)
    NW = _shift(sk, -1, -1);  SE = _shift(sk,  1,  1)

    center = (sk > 0)
    Np = center & (N  > 0); Sp = center & (S  > 0)
    Ep = center & (E  > 0); Wp = center & (W_ > 0)
    NEp = center & (NE > 0); SWp = center & (SW > 0)
    NWp = center & (NW > 0); SEp = center & (SE > 0)

    colinear = (Ep & Wp) | (Np & Sp) | (NEp & SWp) | (NWp & SEp)
    j_corners = ((nb == 2) & (~colinear)).astype(np.uint8)

    jmask = ((j_branch > 0) | (j_corners > 0)).astype(np.uint8)
    if int(jmask.sum()) == 0:
        return []

    r = max(1, int(round(eps_merge_px)))
    K = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*r+1, 2*r+1))
    jmask_d = cv2.dilate(jmask, K)
    nlabels, labels = cv2.connectedComponents(jmask_d)

    pts: list[tuple[int, int]] = []
    for lab in range(1, nlabels):
        ys, xs = np.where(labels == lab)
        if len(ys) == 0: 
            continue
        y = int(round(ys.mean()))
        x = int(round(xs.mean()))
        pts.append((y, x))
    return pts

def junctions_to_heatmap(
    juncs: list[tuple[int, int]],
    H: int,
    W: int,
    sigma: float = 2.0,
    peak_radius: int = 2
) -> np.ndarray:
    hm = np.zeros((H, W), np.float32)
    if not juncs:
        return hm
    pr = int(max(1, round(peak_radius)))
    for (y, x) in juncs:
        if 0 <= y < H and 0 <= x < W:
            cv2.circle(hm, (int(x), int(y)), pr, 1.0, -1)
    k = int(max(3, 2*int(3*sigma)+1))
    hm = cv2.GaussianBlur(hm, (k, k), sigmaX=sigma, sigmaY=sigma)
    return np.clip(hm, 0, 1)
