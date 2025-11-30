# scripts/inspect_dataset_item.py
import argparse, os, csv, json
from pathlib import Path
import numpy as np
import torch, cv2
import matplotlib.pyplot as plt

import plania_core.datasets.svgjson_dataset as dsmod
from plania_core.datasets.svgjson_dataset import SvgJsonFloorDataset, CLASS_ORDER

def _ensure_dir(p: Path): p.mkdir(parents=True, exist_ok=True)

def _to_rgb(image_t: torch.Tensor):
    img = image_t.detach().cpu().numpy()
    C, H, W = img.shape
    if C == 1:
        g = (img[0] * 255.0).clip(0,255).astype(np.uint8)
        return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
    return (np.transpose(img, (1,2,0)) * 255.0).clip(0,255).astype(np.uint8)

def _overlay_mask(rgb, mask01, color=(255,0,0), alpha=0.35):
    m = (mask01>0).astype(np.uint8);  m = m[0] if m.ndim==3 else m
    color_img = np.zeros_like(rgb); color_img[:] = color
    overlay = rgb.copy()
    overlay[m>0] = (overlay[m>0]*(1-alpha) + color_img[m>0]*alpha).astype(np.uint8)
    return overlay

def _overlay_heatmap(rgb, hm, alpha=0.5):
    hm = hm[0] if hm.ndim==3 else hm
    hm = (hm - hm.min())/(hm.max()-hm.min()+1e-6)
    cm = cv2.applyColorMap((hm*255).astype(np.uint8), cv2.COLORMAP_JET)
    return cv2.addWeighted(rgb, 1.0, cm, alpha, 0)

def _read_points_csv(p: Path):
    pts = []
    if not p.exists(): return pts
    with p.open("r", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            try:
                y = float(row["y"]); x = float(row["x"]); c = int(float(row["class"]))
                pts.append((x,y,c))
            except Exception: pass
    return pts

def _draw_points(rgb, pts, color=(0,255,0), r=3):
    out = rgb.copy(); H,W = out.shape[:2]
    for (x,y,_) in pts:
        xi, yi = int(round(x)), int(round(y))
        if 0<=xi<W and 0<=yi<H: cv2.circle(out, (xi,yi), r, color, -1)
    return out

def _req_from_json(json_path: Path):
    j = json.loads(json_path.read_text(encoding="utf-8"))
    # Usa las utilidades del dataset ACTUAL
    counts = dsmod._extract_room_counts(j)   # <- importante
    vec = np.zeros((len(CLASS_ORDER),), np.float32)
    for i,k in enumerate(CLASS_ORDER): vec[i] = float(counts.get(k,0.0))
    s = float(vec.sum());  vec = vec/s if s>0 else vec
    return counts, vec

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--index", type=int, default=1)
    ap.add_argument("--H", type=int, default=1024)
    ap.add_argument("--W", type=int, default=1600)
    ap.add_argument("--channels", type=int, default=1, choices=[1,3])
    ap.add_argument("--require-gt", action="store_true")
    ap.add_argument("--joints-gt-mode", type=str, default="csv", choices=["csv","svg","off"])
    ap.add_argument("--outdir", type=str, default="out_dbg")
    args = ap.parse_args()

    print(f"[debug] usando dataset desde: {dsmod.__file__}")

    ds = SvgJsonFloorDataset(
        root=args.root, H=args.H, W=args.W,
        require_gt=args.require_gt,
        heads=("wall_mask","joints"),
        out_channels=args.channels,
        joints_gt_mode=args.joints_gt_mode,
        hm_sigma=2.0, hm_peak_radius=2,
        eps_merge_px=4.0, ang_tol_deg=22.5
    )
    if len(ds)==0: raise RuntimeError(f"Dataset vacío en {args.root}")

    idx = args.index
    if not (0<=idx<len(ds)): raise IndexError(f"Índice {idx} fuera de 0..{len(ds)-1}")

    batch = ds[idx]; meta = batch.get("meta", {})
    case_dir = Path(meta.get("case_dir",""))
    print("== SAMPLE ==")
    print(f"idx: {idx} | case_dir: {case_dir}")
    print(f"image shape: {tuple(batch['image'].shape)} dtype={batch['image'].dtype} "
          f"range: {batch['image'].min().item():.4f}..{batch['image'].max().item():.4f}")
    print(f"req shape: {tuple(batch['req'].shape)} | sum={batch['req'].sum().item():.4f}")
    for i,c in enumerate(CLASS_ORDER):
        print(f"  {c:>12}: {float(batch['req'][i]):.4f}")

    # ---- compara con JSON directo ----
    json_p = case_dir/"model.json"
    if json_p.exists():
        counts, vec = _req_from_json(json_p)
        print("\n[json] conteos:", counts)
        print("[json] vector norm:", [round(float(v),4) for v in vec.tolist()])
        # diferencia absoluta
        diff = np.abs(vec - batch["req"].cpu().numpy())
        print("[cmp] |json - dataset|:", [round(float(d),6) for d in diff.tolist()])
    else:
        print("\n[json] NO existe:", json_p)

    if "seg_target" in batch:
        seg = batch["seg_target"]
        uniq = torch.unique(seg).cpu().numpy().tolist()
        print(f"seg_target shape: {tuple(seg.shape)} dtype={seg.dtype} unique={uniq} sum={int(seg.sum())}")

    if "heatmaps" in batch:
        hm = batch["heatmaps"]
        print(f"heatmaps shape: {tuple(hm.shape)} dtype={hm.dtype} "
              f"min={hm.min().item():.4f} max={hm.max().item():.4f} mean={hm.mean().item():.4f}")
        hot = int((hm > 0.3).sum().item())
        print(f"heatmaps > 0.3: {hot} px")

    print("meta:", meta)

    # ---- Visuales ----
    outdir = Path(args.outdir)/f"idx_{idx:03d}"; _ensure_dir(outdir)
    rgb = _to_rgb(batch["image"])
    cv2.imwrite(str(outdir/"image.png"), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))

    if "seg_target" in batch:
        seg_ov = _overlay_mask(rgb, batch["seg_target"].cpu().numpy(), (255,0,0), 0.35)
        cv2.imwrite(str(outdir/"overlay_seg.png"), cv2.cvtColor(seg_ov, cv2.COLOR_RGB2BGR))
    if "heatmaps" in batch:
        hm_ov = _overlay_heatmap(rgb, batch["heatmaps"].cpu().numpy()[0], 0.45)
        cv2.imwrite(str(outdir/"overlay_heatmap.png"), cv2.cvtColor(hm_ov, cv2.COLOR_RGB2BGR))

    # CSV points (si existen)
    icons_p, juncs_p, opens_p = case_dir/"icons.csv", case_dir/"junctions.csv", case_dir/"openings.csv"
    vis = rgb.copy()
    if icons_p.exists():  vis = _draw_points(vis, _read_points_csv(icons_p), (0,255,0), 3);  print(f"icons.csv: {sum(1 for _ in _read_points_csv(icons_p))} puntos")
    if juncs_p.exists():  vis = _draw_points(vis, _read_points_csv(juncs_p), (255,255,0), 3);print(f"junctions.csv: {sum(1 for _ in _read_points_csv(juncs_p))} puntos")
    if opens_p.exists():  vis = _draw_points(vis, _read_points_csv(opens_p), (0,255,255), 3); print(f"openings.csv: {sum(1 for _ in _read_points_csv(opens_p))} puntos")
    cv2.imwrite(str(outdir/"overlay_csv_points.png"), cv2.cvtColor(vis, cv2.COLOR_RGB2BGR))

    print(f"\nGuardado en: {outdir}")

if __name__ == "__main__":
    main()
