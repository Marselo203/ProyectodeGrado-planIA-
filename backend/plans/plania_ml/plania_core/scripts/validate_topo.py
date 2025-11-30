# plania_core/scripts/validate_topo.py
from __future__ import annotations
import os, json, argparse
import numpy as np
import torch
from torch.utils.data import DataLoader
import torch.nn.functional as F
from ruamel.yaml import YAML

from plania_core.datasets.svg_json_dataset import SvgJsonFloorDataset
from plania_core.models.plania_net import PlaniaNet
from plania_core.utils.seed import set_seed
from plania_core.utils.heatmap import nms_peaks
from plania_core.training.metrics import binary_iou

def load_cfg(path: str):
    yaml = YAML(typ="safe")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.load(f)

def match_points(pred: np.ndarray, gt: np.ndarray, max_d: float) -> tuple[int,int,int]:
    """
    Emparejamiento por distancia. Usa Hungarian si SciPy está disponible; si no, greedy O(N^2).
    pred, gt: np.ndarray [N,2] en (y,x)
    """
    if len(gt) == 0 and len(pred) == 0: return 0,0,0
    if len(gt) == 0: return 0, len(pred), 0
    if len(pred) == 0: return 0, 0, len(gt)

    try:
        from scipy.optimize import linear_sum_assignment
        D = np.linalg.norm(pred[:, None, :] - gt[None, :, :], axis=2)
        ri, ci = linear_sum_assignment(D)
        ok = D[ri, ci] <= max_d
        tp = int(ok.sum()); fp = int(len(pred) - tp); fn = int(len(gt) - tp)
        return tp, fp, fn
    except Exception:
        # Greedy: toma el par más cercano <= max_d hasta agotar
        D = np.linalg.norm(pred[:, None, :] - gt[None, :, :], axis=2)
        used_p = np.zeros(len(pred), dtype=bool)
        used_g = np.zeros(len(gt), dtype=bool)
        tp = 0
        while True:
            # buscar mínimo no usado
            Dmask = D.copy()
            Dmask[used_p, :] = np.inf
            Dmask[:, used_g] = np.inf
            i = np.argmin(Dmask)  # index en aplanado
            if not np.isfinite(Dmask.flat[i]): break
            r, c = np.unravel_index(i, Dmask.shape)
            if Dmask[r, c] <= max_d:
                tp += 1
                used_p[r] = True; used_g[c] = True
            else:
                break
        fp = int((~used_p).sum())
        fn = int((~used_g).sum())
        return tp, fp, fn

def f1_from_counts(tp:int, fp:int, fn:int) -> tuple[float,float,float]:
    prec = tp / (tp + fp + 1e-9)
    rec  = tp / (tp + fn + 1e-9)
    f1   = 2 * prec * rec / (prec + rec + 1e-9)
    return float(prec), float(rec), float(f1)

def peaks_from_heatmap(hm: np.ndarray, thr: float, min_dist: int) -> np.ndarray:
    return nms_peaks(hm, thr=thr, min_dist=min_dist)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--ckpt",   required=True)
    ap.add_argument("--split",  default="val", choices=["train","val","test"])
    args = ap.parse_args()

    cfg = load_cfg(args.config)
    set_seed(cfg["train"].get("seed", 1337))

    # --- dataset & loader (igual que en train.py) ---
    if args.split == "train":
        split_dir = cfg["data"]["train_split"]
    elif args.split == "val":
        split_dir = cfg["data"]["val_split"]
    else:
        split_dir = cfg["data"]["test_split"]

    size = cfg["data"]["image_size"]
    seg_mode  = cfg.get("model", {}).get("segmentation_mode", "binary")
    use_rooms = cfg.get("use_room_polygons", False)

    ds = SvgJsonFloorDataset(
        split_dir, image_size=size, mode=args.split, heatmap_channels=1,
        segmentation_mode=seg_mode, use_room_polygons=use_rooms
    )
    dl = DataLoader(ds, batch_size=1, shuffle=False,
                    num_workers=cfg["train"].get("num_workers", 4),
                    pin_memory=True, drop_last=False)

    # --- modelo (mismos args que en train.py) ---
    req_dim = ds[0]["req"].shape[0] if len(ds) > 0 else 8
    heads = cfg["model"].get("heads", {"wall_mask":1, "joints":1})
    model = PlaniaNet(
        in_ch=cfg["data"].get("channels", 3),
        req_dim=req_dim,
        num_seg_classes=2,
        heatmap_channels=heads.get("joints", 1),
        dropout=cfg["model"].get("dropout", 0.15),
        backbone=cfg["model"].get("backbone", "resnet34"),
        heads=heads,
    )

    ckpt = torch.load(args.ckpt, map_location="cpu")
    sd = ckpt.get("model", ckpt.get("state_dict", ckpt))
    model.load_state_dict(sd, strict=False)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device).eval()

    # --- umbrales de YAML ---
    wall_thr   = cfg["postproc"].get("wall_thr", 0.5)
    joint_thr  = cfg["postproc"].get("joint_peak_thr", 0.2)
    nms_radius = cfg["postproc"].get("nms_radius", 3)
    joint_maxd = cfg["postproc"].get("joint_max_dist_px", 5)

    # --- acumuladores ---
    iou_sum = 0.0; iou_n = 0
    J_tp=J_fp=J_fn=0

    with torch.inference_mode():
        for batch in dl:
            img  = batch["image"].to(device)
            req  = batch["req"].to(device)
            seg_t = batch["seg_target"]          # [H,W]
            hm_t  = batch["heatmaps"]            # [1,H,W]

            out = model(img, req)

            # MUROS (IoU)
            seg_logits = F.interpolate(out["seg_logits"], size=seg_t.shape[-2:], mode="bilinear", align_corners=False)
            if seg_logits.shape[1] == 2:
                wall_prob = torch.softmax(seg_logits, dim=1)[:, 1:2]
            else:
                wall_prob = torch.sigmoid(seg_logits)
            iou = binary_iou(wall_prob, seg_t)
            iou_sum += iou; iou_n += 1

            # JUNTAS (F1 por objeto con picos + matching)
            heatmaps = F.interpolate(out["heatmaps"], size=hm_t.shape[-2:], mode="bilinear", align_corners=False)
            hm_pred = torch.sigmoid(heatmaps)[0, 0].cpu().numpy()
            hm_gt   = hm_t[0, 0].cpu().numpy()

            pred_pts = peaks_from_heatmap(hm_pred, thr=joint_thr, min_dist=nms_radius)   # (N,2) en (y,x)
            yy, xx = np.where(hm_gt >= joint_thr)
            gt_pts = np.stack([yy, xx], 1) if len(yy) else np.zeros((0, 2), dtype=int)

            tp, fp, fn = match_points(pred_pts, gt_pts, max_d=joint_maxd)
            J_tp += tp; J_fp += fp; J_fn += fn

    prec, rec, f1 = f1_from_counts(J_tp, J_fp, J_fn)
    out = {
        "split": args.split,
        "iou_wall_mean": float(iou_sum / max(1, iou_n)),
        "joints": {"precision": prec, "recall": rec, "f1": f1, "tp": int(J_tp), "fp": int(J_fp), "fn": int(J_fn)},
    }
    print(json.dumps(out, indent=2))

if __name__ == "__main__":
    main()
