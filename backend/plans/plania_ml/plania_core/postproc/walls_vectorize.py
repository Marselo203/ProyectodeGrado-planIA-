# plania_core/postproc/walls_vectorize.py
from __future__ import annotations
import numpy as np
import cv2
from math import atan2, degrees

def _try_skeletonize(bin255: np.ndarray) -> np.ndarray:
    """Devuelve esqueleto 1 px si hay librería, si no devuelve entrada limpia."""
    b = (bin255 > 0).astype(np.uint8) * 255
    # intento 1: scikit-image
    try:
        from skimage.morphology import skeletonize
        sk = skeletonize((b > 0).astype(bool)).astype(np.uint8) * 255
        return sk
    except Exception:
        pass
    # intento 2: OpenCV contrib
    try:
        import cv2.ximgproc as xip
        return xip.thinning(b)
    except Exception:
        # fallback: sólo cierre morfológico leve
        k = cv2.getStructuringElement(cv2.MORPH_RECT, (3,3))
        return cv2.morphologyEx(b, cv2.MORPH_OPEN, k, iterations=1)

def _hough_segments(skel255: np.ndarray, min_len: int = 20, max_gap: int = 5, rho: float = 1.0, theta: float = np.pi/180):
    """Obtiene segmentos con Hough probabilística."""
    lines = cv2.HoughLinesP(skel255, rho=rho, theta=theta, threshold=20,
                            minLineLength=min_len, maxLineGap=max_gap)
    segs = []
    if lines is not None:
        for L in lines[:,0,:]:
            x1,y1,x2,y2 = map(float, L)
            segs.append(((x1,y1),(x2,y2)))
    return segs

def _angle_deg(p1, p2):
    return (degrees(atan2(p2[1]-p1[1], p2[0]-p1[0])) + 360.0) % 180.0

def _merge_colinear(segs, ang_tol: float = 8.0, gap_tol: float = 10.0):
    """Funde segmentos casi colineales y próximos en una polilínea simple."""
    if not segs: return segs
    used = [False]*len(segs)
    merged = []

    def _dist(a,b):
        return np.hypot(a[0]-b[0], a[1]-b[1])

    for i,s in enumerate(segs):
        if used[i]: continue
        (a1,a2) = s
        ang = _angle_deg(a1,a2)
        changed = True
        used[i]=True
        while changed:
            changed=False
            for j,t in enumerate(segs):
                if used[j]: continue
                (b1,b2)=t
                ang2 = _angle_deg(b1,b2)
                dang = min(abs(ang-ang2), 180-abs(ang-ang2))
                if dang <= ang_tol:
                    # probar unir por extremos más cercanos
                    candidates = [(a1,b1),(a1,b2),(a2,b1),(a2,b2)]
                    dmin, pair = min(((_dist(p,q), (p,q)) for p,q in candidates), key=lambda x: x[0])
                    if dmin <= gap_tol:
                        # extender extremos
                        pts = [a1,a2,b1,b2]
                        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                        # proyección simple: toma extremos más alejados
                        # (para robustez rápida sin fitting)
                        idxs = np.argsort(xs+ys)  # dummy, sólo para evitar warning
                        # elige las dos más alejadas por distancia
                        best = None; pair2=None
                        for u in pts:
                            for v in pts:
                                d = _dist(u,v)
                                if best is None or d>best:
                                    best=d; pair2=(u,v)
                        a1,a2 = pair2
                        ang = _angle_deg(a1,a2)
                        used[j]=True
                        changed=True
        merged.append((a1,a2))
    return merged

def vectorize_wall_mask(mask255: np.ndarray,
                        skeletonize: bool = True,
                        min_len: int = 20,
                        max_gap: int = 5,
                        ang_tol: float = 8.0,
                        gap_tol: float = 10.0):
    """
    Recibe máscara binaria 0/255. Devuelve lista de segmentos ((x1,y1),(x2,y2)).
    """
    if skeletonize:
        sk = _try_skeletonize(mask255)
    else:
        sk = mask255.copy()
    segs = _hough_segments(sk, min_len=min_len, max_gap=max_gap)
    segs = _merge_colinear(segs, ang_tol=ang_tol, gap_tol=gap_tol)
    return segs
