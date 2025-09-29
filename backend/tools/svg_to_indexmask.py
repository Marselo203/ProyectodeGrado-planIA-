# tools/svg_to_indexmask.py
import re
from pathlib import Path
import numpy as np
import cv2
from lxml import etree
import cairosvg

from class_map import CLASSES, NAME_TO_IDX, RAW_TO_CANON, SEMANTIC_ID_TO_CANON

INK_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"

def _group_label(el):
    cur = el
    while cur is not None:
        lab = cur.get(INK_LABEL)
        if lab:
            return lab.strip().lower()
        cur = cur.getparent()
    return None

def _canon_from_label(label: str):
    if not label: return None
    key = re.sub(r"\s+", "", label)  # 'layer wall' -> 'layerwall'
    return RAW_TO_CANON.get(key)

def _canon_from_semantic(el):
    sid = el.get("semantic-id")
    if not sid: return None
    try:
        sid_int = int(sid)
        return SEMANTIC_ID_TO_CANON.get(sid_int)
    except Exception:
        return SEMANTIC_ID_TO_CANON.get(sid)

def _element_canon(el):
    c = _canon_from_label(_group_label(el))
    if c is None:
        c = _canon_from_semantic(el)
    return c

def _render_mask_for_class(root, target_canon: str, W: int, H: int):
    t2 = etree.fromstring(etree.tostring(root))

    # Primero ocultamos todo
    for el in t2.iter():
        style = el.get("style") or ""
        if "display:" in style:
            style = re.sub(r"display\s*:[^;]+", "display:none", style)
        else:
            style += ";display:none"
        el.set("style", style)

    # Luego re-mostramos SOLO los elementos cuya clase sea la deseada
    for el in t2.iter():
        canon = _element_canon(el)
        if canon == target_canon:
            style = el.get("style") or ""
            if "display:" in style:
                style = re.sub(r"display\s*:[^;]+", "display:inline", style)
            else:
                style += ";display:inline"
            el.set("style", style)

    svg_bytes = etree.tostring(t2)
    png = cairosvg.svg2png(bytestring=svg_bytes, output_width=W, output_height=H)
    arr = np.frombuffer(png, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)  # BGRA
    alpha = img[:, :, 3] if img.shape[2] == 4 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    mask = cv2.threshold(alpha, 1, 255, cv2.THRESH_BINARY)[1]
    if target_canon == "wall":
        mask = cv2.dilate(mask, np.ones((3,3), np.uint8), iterations=1)  # engrosa muros
    return mask

def svg_to_index_mask(svg_path: Path, ref_png_path: Path, out_mask_path: Path):
    ref = cv2.imread(str(ref_png_path), cv2.IMREAD_COLOR)
    if ref is None:
        raise FileNotFoundError(ref_png_path)
    H, W = ref.shape[:2]

    tree = etree.parse(str(svg_path))
    root = tree.getroot()

    # ¿existe al menos una clase detectable?
    found_any = False
    idxmask = np.zeros((H, W), np.uint8)
    for canon in NAME_TO_IDX.keys():
        if canon == "background": 
            continue
        # ¿está esta clase en el SVG?
        present = False
        for el in root.iter():
            if _element_canon(el) == canon:
                present = True
                break
        if not present:
            continue

        found_any = True
        m = _render_mask_for_class(root, canon, W, H)
        idx = NAME_TO_IDX[canon]
        idxmask = np.where(m > 0, idx, idxmask).astype(np.uint8)

    out_mask_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_mask_path), idxmask)
    if not found_any:
        print(f"[WARN] {svg_path.name}: no se detectaron clases (revisa RAW_TO_CANON/SEMANTIC_ID_TO_CANON)")

if __name__ == "__main__":
    import argparse, shutil, random
    p = argparse.ArgumentParser()
    p.add_argument("--svg_dir", required=True)
    p.add_argument("--png_dir", required=True)
    p.add_argument("--out_dir", default="data/planseg")
    a = p.parse_args()

    svg_dir = Path(a.svg_dir); png_dir = Path(a.png_dir)
    out_images = Path(a.out_dir)/"images"; out_masks = Path(a.out_dir)/"masks"; out_splits=Path(a.out_dir)/"splits"
    out_images.mkdir(parents=True, exist_ok=True); out_masks.mkdir(parents=True, exist_ok=True); out_splits.mkdir(parents=True, exist_ok=True)

    stems = []
    for svg in sorted(svg_dir.glob("*.svg")):
        stem = svg.stem
        base = png_dir/(stem+".png")
        if not base.exists(): 
            continue
        # copia/symlink imagen
        dst = out_images/base.name
        try:
            if dst.exists(): dst.unlink()
            dst.symlink_to(base.resolve())
        except Exception:
            shutil.copyfile(base, dst)
        # genera máscara
        svg_to_index_mask(svg, base, out_masks/(stem+".png"))
        stems.append(stem)

    random.shuffle(stems)
    n_val = max(1, int(0.1*len(stems)))
    (out_splits/"train.txt").write_text("\n".join(stems[n_val:]))
    (out_splits/"val.txt").write_text("\n".join(stems[:n_val]))
    print(f"OK: {len(stems)} imágenes → {a.out_dir}")
