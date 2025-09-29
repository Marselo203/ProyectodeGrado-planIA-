# tools/coco_to_indexmask.py
import os, json, argparse, shutil, math
from pathlib import Path
import numpy as np
import cv2

try:
    from pycocotools import mask as maskUtils  # opcional
    HAS_COCO = True
except Exception:
    HAS_COCO = False

from class_map import CLASSES, NAME_TO_IDX, RAW_TO_CANON  # tu mapeo

def ann_to_mask(ann, h, w):
    """Devuelve máscara binaria (H,W) de una anotación COCO (polygon o RLE)."""
    seg = ann.get("segmentation")
    if seg is None:
        return np.zeros((h,w), np.uint8)
    # Polígonos (lista de listas)
    if isinstance(seg, list):
        m = np.zeros((h,w), np.uint8)
        for poly in seg:
            pts = np.array(poly, dtype=np.float32).reshape(-1, 2)
            cv2.fillPoly(m, [pts.astype(np.int32)], 255)
        return m
    # RLE
    if isinstance(seg, dict) and "counts" in seg:
        if not HAS_COCO:
            return np.zeros((h,w), np.uint8)
        rle = seg if isinstance(seg["counts"], str) else maskUtils.frPyObjects(seg, h, w)
        m = maskUtils.decode(rle)
        if m.ndim == 3: m = m[...,0]
        return (m.astype(np.uint8) * 255)
    return np.zeros((h,w), np.uint8)

def build_cat_maps(coco):
    id_to_name = {c["id"]: c["name"].strip().lower() for c in coco["categories"]}
    id_to_idx  = {}
    for cid, raw in id_to_name.items():
        canon = RAW_TO_CANON.get(raw)
        if canon is None:
            id_to_idx[cid] = 0  # background
        else:
            id_to_idx[cid] = NAME_TO_IDX[canon]
    return id_to_name, id_to_idx

def main(args):
    ann = json.load(open(args.annotations, "r"))
    images = {img["id"]: img for img in ann["images"]}
    id_to_name, id_to_idx = build_cat_maps(ann)

    out_images = Path(args.out) / "images"
    out_masks  = Path(args.out) / "masks"
    out_splits = Path(args.out) / "splits"
    out_images.mkdir(parents=True, exist_ok=True)
    out_masks.mkdir(parents=True, exist_ok=True)
    out_splits.mkdir(parents=True, exist_ok=True)

    # indexa anotaciones por image_id
    anns_by_img = {}
    for a in ann["annotations"]:
        anns_by_img.setdefault(a["image_id"], []).append(a)

    ids = []
    for img_id, img in images.items():
        file_name = img["file_name"]  # ruta relativa en coco
        src = Path(args.images_root) / file_name
        if not src.exists():  # intenta sólo el nombre base
            src = Path(args.images_root) / Path(file_name).name
        if not src.exists():
            print("WARN: missing image", file_name); continue

        # copia o symlink la imagen
        out_img = out_images / Path(file_name).name
        if args.symlink:
            try:
                if out_img.exists(): out_img.unlink()
                out_img.symlink_to(src.resolve())
            except Exception:
                shutil.copyfile(src, out_img)
        else:
            shutil.copyfile(src, out_img)

        H, W = img["height"], img["width"]
        mask = np.zeros((H,W), np.uint8)

        for a in anns_by_img.get(img_id, []):
            cls_idx = id_to_idx.get(a["category_id"], 0)
            if cls_idx == 0:  # ignora background
                continue
            m = ann_to_mask(a, H, W)
            mask = np.where(m>0, cls_idx, mask).astype(np.uint8)

        stem = Path(file_name).stem
        cv2.imwrite(str(out_masks / f"{stem}.png"), mask)
        ids.append(stem)

    # splits simples
    ids = sorted(ids)
    n = len(ids)
    n_val = max(1, int(n * float(args.val_ratio)))
    val_ids = ids[:n_val]
    train_ids = ids[n_val:]

    (out_splits/"train.txt").write_text("\n".join(train_ids))
    (out_splits/"val.txt").write_text("\n".join(val_ids))
    print(f"Listo: {len(train_ids)} train / {len(val_ids)} val → {args.out}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--annotations", required=True, help="ruta a annotations.json (COCO)")
    p.add_argument("--images_root", required=True, help="carpeta base de imágenes")
    p.add_argument("--out", default="data/planseg")
    p.add_argument("--val_ratio", default=0.1, type=float)
    p.add_argument("--symlink", action="store_true")
    args = p.parse_args()
    main(args)
