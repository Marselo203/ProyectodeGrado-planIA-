# plania_core/utils/heatmap.py
from __future__ import annotations
from typing import List, Tuple
import numpy as np
import cv2

def _to_numpy(x):
    try:
        import torch
        if isinstance(x, torch.Tensor):
            return x.detach().cpu().numpy()
    except Exception:
        pass
    return np.asarray(x)

def nms_peaks(hm, thr: float = 0.3, min_dist: int = 3, max_peaks: int = 2048):
    """
    Extrae picos (y,x) de un heatmap 2D usando NMS por vecindario cuadrado.
    - hm: array [H,W] (numpy o torch)
    - thr: umbral de activación
    - min_dist: distancia mínima entre picos (en px)
    - max_peaks: límite de seguridad

    Devuelve: np.ndarray de shape [N,2] con (y,x)
    """
    H, W = _to_numpy(hm).shape
    Hm = _to_numpy(hm).astype(np.float32)
    if Hm.ndim != 2:
        raise ValueError(f"nms_peaks espera 2D, llegó {Hm.shape}")

    # 1) umbral
    mask = Hm >= float(thr)
    if not mask.any():
        return np.zeros((0, 2), dtype=np.int32)

    # 2) máximos locales por ventana (dilate via max-filter)
    #    Implementación pura numpy: desplazamos y tomamos el máximo
    r = int(max(1, min_dist))
    pad = r
    Hpad = H + 2*pad
    Wpad = W + 2*pad
    base = np.full((Hpad, Wpad), -np.inf, dtype=np.float32)
    base[pad:pad+H, pad:pad+W] = Hm

    # max-pool cuadrado de tamaño (2r+1)
    pooled = np.full_like(Hm, -np.inf)
    for dy in range(-r, r+1):
        sy = pad + dy
        for dx in range(-r, r+1):
            sx = pad + dx
            win = base[sy:sy+H, sx:sx+W]
            pooled = np.maximum(pooled, win)

    # 3) puntos que son máximos locales y pasan umbral
    is_peak = mask & (Hm >= pooled - 1e-12)

    ys, xs = np.where(is_peak)
    if ys.size == 0:
        return np.zeros((0, 2), dtype=np.int32)

    # 4) ordenar por score y hacer supresión adicional (greedy) para evitar empates muy pegados
    scores = Hm[ys, xs]
    order = np.argsort(-scores)
    ys, xs = ys[order], xs[order]

    keep_y = []
    keep_x = []
    min_dist2 = (min_dist * min_dist)
    for y, x in zip(ys, xs):
        if len(keep_y) == 0:
            keep_y.append(int(y)); keep_x.append(int(x))
            if len(keep_y) >= max_peaks: break
            continue
        # distancia al cuadrado al conjunto ya aceptado
        dy = np.asarray(keep_y, dtype=np.int32) - int(y)
        dx = np.asarray(keep_x, dtype=np.int32) - int(x)
        d2 = (dy*dy + dx*dx)
        if (d2 >= min_dist2).all():
            keep_y.append(int(y)); keep_x.append(int(x))
            if len(keep_y) >= max_peaks: break

    return np.stack([np.asarray(keep_y, dtype=np.int32),
                     np.asarray(keep_x, dtype=np.int32)], axis=1)
def gaussian2d_kernel(ks: int = 13, sigma: float = 3.0) -> np.ndarray:
    assert ks % 2 == 1, "kernel size must be odd"
    ax = np.arange(-(ks//2), ks//2 + 1, 1, dtype=np.float32)
    xx, yy = np.meshgrid(ax, ax)
    k = np.exp(-(xx**2 + yy**2) / (2.0 * sigma * sigma))
    k /= (2.0 * np.pi * sigma * sigma)
    k /= k.max() + 1e-8
    return k.astype(np.float32)

def draw_points_heatmap(
    h: int, w: int,
    points: List[Tuple[float, float]],
    ks: int = 13, sigma: float = 3.0
) -> np.ndarray:
    """Devuelve un heatmap [H,W] con picos Gauss en 'points'."""
    hm = np.zeros((h, w), dtype=np.float32)
    if not points:
        return hm
    k = gaussian2d_kernel(ks, sigma)
    r = ks // 2
    for (x, y) in points:
        xi, yi = int(round(x)), int(round(y))
        if xi < 0 or yi < 0 or xi >= w or yi >= h:
            continue
        x0, x1 = max(0, xi - r), min(w, xi + r + 1)
        y0, y1 = max(0, yi - r), min(h, yi + r + 1)
        kx0, ky0 = r - (xi - x0), r - (yi - y0)
        kx1, ky1 = kx0 + (x1 - x0), ky0 + (y1 - y0)
        hm[y0:y1, x0:x1] = np.maximum(hm[y0:y1, x0:x1], k[ky0:ky1, kx0:kx1])
    return hm

def stack_multi_channel_heatmaps(
    h: int, w: int,
    channel_points: List[List[Tuple[float, float]]],
    ks: int = 13, sigma: float = 3.0
) -> np.ndarray:
    """channel_points: lista de listas de puntos por canal -> [C,H,W]."""
    C = len(channel_points)
    out = np.zeros((C, h, w), dtype=np.float32)
    for c in range(C):
        out[c] = draw_points_heatmap(h, w, channel_points[c], ks, sigma)
    return out

