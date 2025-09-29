# tools/coco_vis_to_indexmask.py
from pathlib import Path
import cv2, numpy as np, argparse, os, shutil

# RANGOS HSV por clase (ajústalos mirando tus coco_vis con pipeta)
# Formato: (Hmin,Smin,Vmin),(Hmax,Smax,Vmax)
RANGES = {
    1: ((0,180,120),(10,255,255)),     # wall (rojo)
    2: ((20,120,120),(35,255,255)),    # door (amarillo)
    3: ((85,80,120),(100,255,255)),    # window (cian)
    4: ((40,80,120),(75,255,255)),     # furniture (verde)
    5: ((140,80,120),(160,255,255)),   # stairs (magenta)
    6: ((130,60,90),(140,255,255)),    # elevator (morado)
    7: ((8,120,120),(18,255,255)),     # table (naranja)
    8: ((100,120,120),(120,255,255)),  # chair (azul)
}

def convert(vis_path, out_mask):
    img = cv2.imread(str(vis_path), cv2.IMREAD_COLOR)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    idx = np.zeros(hsv.shape[:2], np.uint8)
    for cls, (lo, hi) in RANGES.items():
        lo = np.array(lo, np.uint8); hi = np.array(hi, np.uint8)
        m = cv2.inRange(hsv, lo, hi)  # 255 donde cae el color
        # limpia puntos de texto (líneas finas)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3,3),np.uint8))
        idx[m>0] = cls
    cv2.imwrite(str(out_mask), idx)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--vis_dir", required=True)   # carpeta coco_vis
    ap.add_argument("--img_dir", required=True)   # carpeta png base
    ap.add_argument("--out", default="data/planseg")
    a = ap.parse_args()

    out_images = Path(a.out)/"images"; out_masks = Path(a.out)/"masks"; out_splits=Path(a.out)/"splits"
    out_images.mkdir(parents=True, exist_ok=True); out_masks.mkdir(parents=True, exist_ok=True); out_splits.mkdir(parents=True, exist_ok=True)

    stems = []
    for vis in sorted(Path(a.vis_dir).glob("*.png")):
        stem = vis.stem
        base = Path(a.img_dir)/f"{stem}.png"
        if not base.exists(): 
            print("skip no base png", stem); continue
        # copia/symlink imagen base
        dst = out_images/base.name
        try:
            if dst.exists(): dst.unlink()
            dst.symlink_to(base.resolve())
        except Exception:
            shutil.copyfile(base, dst)
        # genera máscara
        convert(vis, out_masks/f"{stem}.png")
        stems.append(stem)

    # split 90/10
    import random
    random.shuffle(stems)
    n_val = max(1, int(0.1*len(stems)))
    (out_splits/"train.txt").write_text("\n".join(stems[n_val:]))
    (out_splits/"val.txt").write_text("\n".join(stems[:n_val]))
    print("hecho:", len(stems), "imágenes →", a.out)
