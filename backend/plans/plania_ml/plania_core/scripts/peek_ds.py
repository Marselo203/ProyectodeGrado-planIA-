# plania_core/scripts/peek_ds.py
from __future__ import annotations
import os, argparse, numpy as np, cv2, torch
from ruamel.yaml import YAML
from plania_core.datasets.svgjson_dataset import SvgJsonFloorDataset

def load_cfg(path: str):
    yaml = YAML(typ="safe")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.load(f)

def _data_root(cfg_data: dict, which: str):
    if which == "train":
        return (cfg_data.get("train_root")
                or cfg_data.get("train_split")
                or cfg_data.get("train_dir")
                or cfg_data.get("train"))
    else:
        return (cfg_data.get("val_root")
                or cfg_data.get("val_split")
                or cfg_data.get("val_dir")
                or cfg_data.get("val"))

def _first_key(d: dict, candidates: list[str]) -> str | None:
    for k in candidates:
        if k in d: return k
    return None

def _to_uint8_img(arr) -> np.ndarray:
    if torch.is_tensor(arr):
        arr = arr.detach().cpu().numpy()
    # formatos posibles: [C,H,W], [H,W], [H,W,C]
    if arr.ndim == 3 and arr.shape[0] in (1,3):      # CHW
        arr = np.transpose(arr, (1,2,0))
    if arr.ndim == 3 and arr.shape[2] == 1:
        arr = arr[:,:,0]
    a = arr.astype(np.float32)
    # si ya está en [0,1], escalar; si no, normalizar por max
    vmax = float(a.max()) if a.size else 1.0
    if vmax > 1.0:
        a = a / (vmax + 1e-6)
    a = np.clip(a, 0, 1) * 255.0
    a = a.astype(np.uint8)
    # si es 2D, duplica a 3 canales para ver mejor
    if a.ndim == 2:
        a = np.stack([a]*3, axis=-1)
    return a

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=str, default="configs/local3060.yaml")
    ap.add_argument("--split", type=str, default="train", choices=["train","val"])
    ap.add_argument("--n", type=int, default=4)
    args = ap.parse_args()

    cfg = load_cfg(args.config)
    dcfg = cfg["data"]

    root = _data_root(dcfg, args.split)
    if not root:
        raise KeyError(f"No encuentro la ruta del split '{args.split}'. "
                       f"Revisa data.train_root/train_split o data.val_root/val_split en {args.config}")
    if not os.path.isdir(root):
        raise FileNotFoundError(f"La carpeta del split no existe: {root}")

    H = int(dcfg.get("H", dcfg.get("image_size", 768)))
    W = int(dcfg.get("W", H))
    out_ch = int(dcfg.get("channels", 3))

    heads_cfg = cfg.get("model", {}).get("heads", {"wall_mask":1, "joints":1, "room_mask":0})
    heads = []
    if heads_cfg.get("wall_mask", 1): heads.append("wall_mask")
    if heads_cfg.get("joints", 1):    heads.append("joints")

    # mismos params de GT de joints que en train.py
    joints_gt_mode = str(dcfg.get("joints_gt_mode", "svg")).lower()
    hm_sigma       = float(dcfg.get("hm_sigma", 2.0))
    hm_peak_radius = int(dcfg.get("hm_peak_radius", 2))
    eps_merge_px   = float(dcfg.get("eps_merge_px", 4.0))
    ang_tol_deg    = float(dcfg.get("ang_tol_deg", 22.5))

    ds = SvgJsonFloorDataset(
        root=root, H=H, W=W, require_gt=True, heads=heads,
        out_channels=out_ch,
        joints_gt_mode=joints_gt_mode, hm_sigma=hm_sigma, hm_peak_radius=hm_peak_radius,
        eps_merge_px=eps_merge_px, ang_tol_deg=ang_tol_deg
    )

    os.makedirs("_peek", exist_ok=True)
    n = min(args.n, len(ds))
    print(f"[peek] split={args.split} root={root}  n={n}  HxW={H}x{W}  heads={heads}")

    nz_hm = 0
    for i in range(n):
        s = ds[i]
        print(f"[{i}] keys={list(s.keys())}")

        # -------- imagen de entrada (clave flexible) --------
        img_key = _first_key(s, ["img","image","input","x","rgb","terrain","raster","render"])
        if img_key is not None:
            img = _to_uint8_img(s[img_key])
            cv2.imwrite(f"_peek/{i:02d}_img.png", img)
            print(f"[{i}] saved _peek/{i:02d}_img.png  shape={img.shape}")
        else:
            print(f"[{i}] (sin clave de imagen conocida)")

        # -------- segmentación (muro) --------
        seg_key = _first_key(s, ["seg_target","seg","mask","segmentation","wall_mask"])
        if seg_key is not None:
            seg = s[seg_key]
            if torch.is_tensor(seg):
                seg = seg.detach().cpu().numpy()
            if seg.ndim == 3 and seg.shape[0] in (1,2):  # one-hot CHW
                # visualiza canal 1 como "wall" si existe
                ch = min(1, seg.shape[0]-1)
                vis = (seg[ch] > 0.5).astype(np.uint8)*255
            else:
                vis = (seg==1).astype(np.uint8)*255
            cv2.imwrite(f"_peek/{i:02d}_seg.png", vis)
            uniq, cnt = np.unique(seg, return_counts=True) if seg.ndim==2 else ([],[])
            print(f"[{i}] seg saved. unique={dict(zip(uniq.tolist(), cnt.tolist())) if len(uniq) else 'one-hot/float'}")
        else:
            print(f"[{i}] (sin clave de segmentación conocida)")

        # -------- heatmap de juntas --------
        hm_key = _first_key(s, ["heatmaps","hm","joints_hm","joints"])
        if hm_key is not None:
            hm = s[hm_key]
            if torch.is_tensor(hm): hm = hm.detach().cpu().numpy()
            if hm.ndim == 3:  # [C,H,W]
                hm = hm[0]
            nz = int((hm > 1e-6).sum()); nz_hm += (nz > 0)
            cv2.imwrite(f"_peek/{i:02d}_hm.png", (np.clip(hm,0,1)*255).astype(np.uint8))
            print(f"[{i}] hm saved. stats: min={float(hm.min()):.4f} max={float(hm.max()):.4f} mean={float(hm.mean()):.4f} nzpix={nz}")
        else:
            print(f"[{i}] (sin clave de heatmap de juntas)")

        # -------- req vector (opcional) --------
        if "req" in s:
            rv = s["req"]
            if torch.is_tensor(rv): rv = rv.detach().cpu().numpy()
            print(f"[{i}] req sum={float(rv.sum()):.3f} dim={rv.shape}")

    print(f"[peek] muestras con heatmap no-vacío: {nz_hm}/{n}")

if __name__ == "__main__":
    main()
