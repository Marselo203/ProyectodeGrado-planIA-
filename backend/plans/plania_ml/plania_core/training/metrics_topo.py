# plania_core/training/metrics_topo.py
from __future__ import annotations
from typing import List, Tuple, Dict
import numpy as np
from scipy.optimize import linear_sum_assignment
import torch
import torch.nn.functional as F
try:
    from scipy.optimize import linear_sum_assignment
    _HAVE_SCIPY = True
except Exception:
    _HAVE_SCIPY = False

@torch.no_grad()
def binary_iou(pred_logits: torch.Tensor, target_mask: torch.Tensor, thr: float = 0.5) -> float:
    """
    IoU binaria promedio por batch.
    - pred_logits: [B,1,H,W] (logits o probs)
    - target_mask: [B,H,W]   (0/1 o bool o int64)
    """
    if pred_logits.ndim == 4 and pred_logits.shape[1] == 1:
        pred = pred_logits
    elif pred_logits.ndim == 3:
        pred = pred_logits.unsqueeze(1)
    else:
        raise ValueError(f"binary_iou: shape inválida {pred_logits.shape}")

    # si parecen logits, usa sigmoid; si ya están en 0..1 no importa
    if pred.max() > 1.0 + 1e-6 or pred.min() < -1e-6:
        pred = torch.sigmoid(pred)

    pred_bin = (pred >= thr).to(torch.bool)                # [B,1,H,W]
    tgt_bin  = (target_mask > 0).to(torch.bool).unsqueeze(1)

    inter = (pred_bin & tgt_bin).sum(dim=(1,2,3)).float()
    union = (pred_bin | tgt_bin).sum(dim=(1,2,3)).float()
    iou = torch.where(union > 0, inter / union, torch.zeros_like(union))
    return float(iou.mean().item())

@torch.no_grad()
def heatmap_f1_pixel(pred: torch.Tensor, target: torch.Tensor, thr: float = 0.35) -> float:
    """
    Pixel-F1 para heatmaps (umbral simple). No es topológica, solo te da una señal grosera.
    - pred, target: [B,C,H,W] en 0..1 (si logits, los sigmoideamos)
    """
    P = pred
    if P.max() > 1.0 + 1e-6 or P.min() < -1e-6:
        P = torch.sigmoid(P)

    Pb = (P >= thr).to(torch.bool)
    Tb = (target >= thr).to(torch.bool)

    tp = (Pb & Tb).sum().float()
    fp = (Pb & ~Tb).sum().float()
    fn = (~Pb & Tb).sum().float()
    prec = tp / (tp + fp + 1e-9)
    rec  = tp / (tp + fn + 1e-9)
    f1   = 2 * prec * rec / (prec + rec + 1e-9)
    return float(f1.item())
def match_points(
    pred: np.ndarray,
    gt: np.ndarray,
    max_d: float = 5.0,
    method: str = "auto",
):
    """
    Empareja puntos (y,x) pred vs gt por distancia.
    Devuelve dict con tp/fp/fn y 'pairs' (índices emparejados).

    Args:
      pred: np.ndarray [Np,2] en (y,x)
      gt:   np.ndarray [Ng,2] en (y,x)
      max_d: distancia máxima para considerar match
      method: 'auto' | 'hungarian' | 'greedy'
    """
    pred = np.asarray(pred, dtype=float).reshape(-1, 2)
    gt   = np.asarray(gt,   dtype=float).reshape(-1, 2)

    if len(pred) == 0 and len(gt) == 0:
        return {"tp": 0, "fp": 0, "fn": 0, "pairs": []}
    if len(pred) == 0:
        return {"tp": 0, "fp": 0, "fn": int(len(gt)),   "pairs": []}
    if len(gt) == 0:
        return {"tp": 0, "fp": int(len(pred)), "fn": 0, "pairs": []}

    if method == "auto":
        method = "hungarian" if _HAVE_SCIPY else "greedy"

    D = np.linalg.norm(pred[:, None, :] - gt[None, :, :], axis=2)  # [Np, Ng]

    pairs = []
    if method == "hungarian":
        ri, ci = linear_sum_assignment(D)
        ok = D[ri, ci] <= max_d
        for r, c, good in zip(ri, ci, ok):
            if good:
                pairs.append((int(r), int(c)))
    else:
        # Greedy: elegir el mínimo global repetidamente
        used_p = np.zeros(len(pred), dtype=bool)
        used_g = np.zeros(len(gt),   dtype=bool)
        while True:
            Dm = D.copy()
            Dm[used_p, :] = np.inf
            Dm[:, used_g] = np.inf
            k = np.argmin(Dm)
            if not np.isfinite(Dm.flat[k]):
                break
            r, c = np.unravel_index(k, Dm.shape)
            if Dm[r, c] <= max_d:
                used_p[r] = True
                used_g[c] = True
                pairs.append((int(r), int(c)))
            else:
                break

    tp = len(pairs)
    fp = int(len(pred) - tp)
    fn = int(len(gt)   - tp)
    return {"tp": tp, "fp": fp, "fn": fn, "pairs": pairs}
import math

def _seg_angle(p1, p2):
    dx, dy = p2[0]-p1[0], p2[1]-p1[1]
    return math.degrees(math.atan2(dy, dx)) % 180.0  # ángulo sin signo

def _ang_diff(a, b):
    d = abs(a-b)
    return min(d, 180.0-d)

def match_segments(
    pred: List[dict],  # {"p1":(x,y), "p2":(x,y)}
    gt:   List[dict],
    end_thr: float = 8.0,     # distancia máx entre endpoints correspondientes
    ang_thr: float = 20.0     # tolerancia angular en grados
) -> Dict:
    if len(pred)==0 and len(gt)==0:
        return {"tp":0,"fp":0,"fn":0,"pairs":[],"precision":1.0,"recall":1.0,"f1":1.0}
    if len(pred)==0:
        return {"tp":0,"fp":0,"fn":len(gt),"pairs":[],"precision":0.0,"recall":0.0,"f1":0.0}
    if len(gt)==0:
        return {"tp":0,"fp":len(pred),"fn":0,"pairs":[],"precision":0.0,"recall":1.0,"f1":0.0}

    # Coste: max de (distancia endpoints) + penalización por ángulo
    def seg_cost(s1, s2):
        a1 = _seg_angle(s1["p1"], s1["p2"])
        a2 = _seg_angle(s2["p1"], s2["p2"])
        ad = _ang_diff(a1, a2)
        # Probar dos emparejamientos de endpoints (p1-p1 & p2-p2) o cruzado
        d11 = np.hypot(s1["p1"][0]-s2["p1"][0], s1["p1"][1]-s2["p1"][1])
        d22 = np.hypot(s1["p2"][0]-s2["p2"][0], s1["p2"][1]-s2["p2"][1])
        d12 = np.hypot(s1["p1"][0]-s2["p2"][0], s1["p1"][1]-s2["p2"][1])
        d21 = np.hypot(s1["p2"][0]-s2["p1"][0], s1["p2"][1]-s2["p1"][1])
        best = min(max(d11, d22), max(d12, d21))
        # Rechazar por ángulo o distancia
        if best > end_thr or ad > ang_thr:
            return 1e6
        return best + 0.1*ad

    # Matriz de coste
    C = np.zeros((len(pred), len(gt)), dtype=np.float32)
    for i, sp in enumerate(pred):
        for j, sg in enumerate(gt):
            C[i,j] = seg_cost(sp, sg)

    r, c = linear_sum_assignment(C)
    pairs=[]
    for i,j in zip(r, c):
        if C[i,j] < 1e6:
            pairs.append((i,j))

    tp=len(pairs); fp=len(pred)-tp; fn=len(gt)-tp
    prec = tp / max(1, tp+fp)
    rec  = tp / max(1, tp+fn)
    f1 = 0.0 if (prec+rec)==0 else 2*prec*rec/(prec+rec)
    return {"tp":tp,"fp":fp,"fn":fn,"pairs":pairs,"precision":prec,"recall":rec,"f1":f1}
