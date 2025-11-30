# plania_core/postproc/walls_from_joints.py
from __future__ import annotations
from typing import List, Tuple, Optional
import numpy as np
import cv2

# ---------------------------------------------------------------------
# Picos/Juntas
# ---------------------------------------------------------------------
def peaks_from_heatmap(hm: np.ndarray, thr: float = 0.35, min_area: int = 4) -> List[Tuple[float, float]]:
    """
    Fallback simple si no existe nms_peaks. hm en [0,1], devuelve lista de (x,y)
    """
    hmb = (hm >= thr).astype(np.uint8) * 255
    n, labels, stats, centroids = cv2.connectedComponentsWithStats(hmb, connectivity=8)
    pts=[]
    for i in range(1, n):
        area = stats[i, cv2.CC_STAT_AREA]
        if area < min_area:
            continue
        cx, cy = centroids[i]
        pts.append((float(cx), float(cy)))
    return pts

def try_nms_peaks(hm: np.ndarray, thr: float, nms_radius: int) -> Optional[List[Tuple[float,float]]]:
    """
    Intenta usar tu NMS si está en el repo, devuelve None si falla.
    """
    try:
        from plania_core.utils.heatmap import nms_peaks  # devuelve (y, x)
        peaks_yx = nms_peaks(hm, thr=float(thr), min_dist=int(nms_radius))
        return [(float(x), float(y)) for (y, x) in peaks_yx]
    except Exception:
        return None

# ---------------------------------------------------------------------
# Utilidades para agrupar en ejes Manhattan y enlazar segmentos
# ---------------------------------------------------------------------
def _cluster_1d(values: np.ndarray, tol: float) -> List[List[int]]:
    """
    Agrupa índices cuyos valores están a <= tol del "centro" del grupo (greedy ordenado).
    """
    if values.size == 0:
        return []
    order = np.argsort(values)
    groups: List[List[int]] = []
    cur_group = [int(order[0])]
    cur_center = float(values[order[0]])
    for idx in order[1:]:
        v = float(values[idx])
        if abs(v - cur_center) <= tol:
            # merge incremental: actualiza centro como media (robusto a outliers)
            cur_group.append(int(idx))
            cur_center = (cur_center * (len(cur_group)-1) + v) / len(cur_group)
        else:
            groups.append(cur_group)
            cur_group = [int(idx)]
            cur_center = v
    groups.append(cur_group)
    return groups

def _pairs_in_axis(sorted_ids: List[int], pts: np.ndarray, axis: int, min_len: float) -> List[Tuple[int,int]]:
    """
    Genera pares consecutivos dentro de un grupo alineado al eje 'axis' (0: x, 1: y).
    Sólo crea segmento si distancia >= min_len.
    """
    pairs: List[Tuple[int,int]] = []
    if len(sorted_ids) < 2:
        return pairs
    # ordenar por la coordenada ortogonal para barrer
    oth = 1 - axis
    order = sorted(sorted_ids, key=lambda i: pts[i, oth])
    for i in range(len(order) - 1):
        i1, i2 = order[i], order[i+1]
        d = abs(float(pts[i2, oth]) - float(pts[i1, oth]))
        if d >= min_len:
            pairs.append((i1, i2))
    return pairs

def _sample_line_score(p1, p2, prob_map: Optional[np.ndarray], step: float = 1.0) -> float:
    """
    Puntúa un segmento muestreando la prob. de muros a lo largo del segmento.
    Si prob_map es None, retorna 1.0 (acepta todo).
    """
    if prob_map is None:
        return 1.0
    x1, y1 = p1; x2, y2 = p2
    length = max(1.0, float(np.hypot(x2-x1, y2-y1)))
    n = int(max(2, np.ceil(length / step)))
    xs = np.linspace(x1, x2, n)
    ys = np.linspace(y1, y2, n)
    H, W = prob_map.shape[:2]
    xs_i = np.clip(xs.round().astype(int), 0, W-1)
    ys_i = np.clip(ys.round().astype(int), 0, H-1)
    vals = prob_map[ys_i, xs_i]
    # score = media de probas
    return float(np.mean(vals))

def _merge_colinear_segments(segs: List[Tuple[Tuple[float,float],Tuple[float,float]]],
                             axis: int, gap_tol: float) -> List[Tuple[Tuple[float,float],Tuple[float,float]]]:
    """
    Funde segmentos colineales (estrictamente verticales si axis=0, horizontales si axis=1)
    que se solapan o separan por <= gap_tol, manteniendo el eje fijo.
    """
    if not segs:
        return []
    oth = 1 - axis
    # Normaliza: para cada seg, ordena extremos por coord ortogonal
    norm = []
    for (x1,y1),(x2,y2) in segs:
        p1 = (x1,y1); p2 = (x2,y2)
        if (axis==0 and y2<y1) or (axis==1 and x2<x1):
            p1,p2 = p2,p1
        norm.append((p1,p2))
    # Orden global por (coord eje fijo, coord ortogonal inicial)
    def key_fn(seg):
        (x1,y1),(x2,y2) = seg
        axis_val = x1 if axis==0 else y1
        ortho_val = y1 if axis==0 else x1
        return (axis_val, ortho_val)
    norm.sort(key=key_fn)

    merged = []
    cur = norm[0]
    for s in norm[1:]:
        (x1a,y1a),(x2a,y2a) = cur
        (x1b,y1b),(x2b,y2b) = s
        # mismo eje fijo (misma x si vertical, o misma y si horizontal) dentro de ~1px
        same_axis = (abs((x1a if axis==0 else y1a) - (x1b if axis==0 else y1b)) <= 1.0)
        if not same_axis:
            merged.append(cur); cur = s; continue
        # ¿se conectan u overlapean en el eje ortogonal?
        end_a = y2a if axis==0 else x2a
        start_b = y1b if axis==0 else x1b
        if start_b - end_a <= gap_tol:
            # unir: extender fin
            if axis==0:
                cur = ((x1a,y1a),(x2a,max(y2a,y2b)))
            else:
                cur = ((x1a,y1a),(max(x2a,x2b),y2a))
        else:
            merged.append(cur); cur = s
    merged.append(cur)
    return merged

def walls_from_joints(
    hm: np.ndarray,
    wall_prob_map: Optional[np.ndarray],
    *,
    peak_thr: float = 0.35,
    nms_radius: int = 3,
    axis_tol: float = 6.0,
    min_len: float = 24.0,
    line_score_thr: float = 0.35,
    step_px: float = 1.0,
    gap_tol: float = 12.0
) -> List[Tuple[Tuple[float,float], Tuple[float,float]]]:
    """
    Construye MUROS (segmentos Manhattan) a partir de picos (juntas) + score con prob de muro.
    - hm: [H,W] ∈ [0,1]
    - wall_prob_map: [H,W] ∈ [0,1] (puede ser None → acepta todo)
    Devuelve lista de segmentos [((x1,y1),(x2,y2)), ...] en coords de imagen.
    """
    # 1) Picos
    pts = try_nms_peaks(hm, thr=peak_thr, nms_radius=nms_radius)
    if pts is None:
        pts = peaks_from_heatmap(hm, thr=peak_thr, min_area=4)

    if len(pts) < 2:
        return []

    pts_arr = np.array(pts, dtype=np.float32)  # [N,2] -> (x,y)

    # 2) Agrupar por x (verticales) y por y (horizontales)
    groups_x = _cluster_1d(pts_arr[:,0], tol=axis_tol)  # verticales: x ~ const
    groups_y = _cluster_1d(pts_arr[:,1], tol=axis_tol)  # horizontales: y ~ const

    cand: List[Tuple[Tuple[float,float],Tuple[float,float]]] = []

    # Verticales: axis=0 (x constante), Orden por y y hacer pares consecutivos
    for g in groups_x:
        pairs = _pairs_in_axis(g, pts_arr, axis=0, min_len=min_len)
        for i1,i2 in pairs:
            p1 = (float(pts_arr[i1,0]), float(pts_arr[i1,1]))
            p2 = (float(pts_arr[i2,0]), float(pts_arr[i2,1]))
            # proyecta a x medio del grupo (fija eje vertical)
            x_mean = float(np.mean(pts_arr[g,0]))
            p1 = (x_mean, p1[1]); p2 = (x_mean, p2[1])
            score = _sample_line_score(p1, p2, wall_prob_map, step=step_px)
            if score >= line_score_thr:
                cand.append((p1,p2))

    # Horizontales: axis=1 (y constante), Orden por x
    for g in groups_y:
        pairs = _pairs_in_axis(g, pts_arr, axis=1, min_len=min_len)
        for i1,i2 in pairs:
            p1 = (float(pts_arr[i1,0]), float(pts_arr[i1,1]))
            p2 = (float(pts_arr[i2,0]), float(pts_arr[i2,1]))
            y_mean = float(np.mean(pts_arr[g,1]))
            p1 = (p1[0], y_mean); p2 = (p2[0], y_mean)
            score = _sample_line_score(p1, p2, wall_prob_map, step=step_px)
            if score >= line_score_thr:
                cand.append((p1,p2))

    if not cand:
        return []

    # 3) Fundir colineales con gap pequeño
    verts = [(a,b) for (a,b) in cand if abs(a[0]-b[0]) < 1.0]  # vertical
    hors  = [(a,b) for (a,b) in cand if abs(a[1]-b[1]) < 1.0]  # horizontal

    verts = _merge_colinear_segments(verts, axis=0, gap_tol=gap_tol)
    hors  = _merge_colinear_segments(hors,  axis=1, gap_tol=gap_tol)

    return [*verts, *hors]
