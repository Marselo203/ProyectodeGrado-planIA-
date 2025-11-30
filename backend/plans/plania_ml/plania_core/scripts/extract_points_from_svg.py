# plania_core/scripts/extract_points_from_svg_lite.py
from pathlib import Path
import argparse
import csv
import numpy as np
import xml.etree.ElementTree as ET
import glob
import os

# Ajusta este import si tu ruta cambia
from plania_core.helpers.house import House


# ------------------ utils ------------------
def _merge_points(points, eps=6.0):
    """Agrupa puntos cercanos (<= eps en x e y) en un solo punto promedio."""
    merged = []
    for p in points:
        px, py = float(p[0]), float(p[1])
        hit = False
        for q in merged:
            if abs(px - q[0]) <= eps and abs(py - q[1]) <= eps:
                # colapsa al promedio para estabilidad
                q[0] = (q[0] + px) / 2.0
                q[1] = (q[1] + py) / 2.0
                hit = True
                break
        if not hit:
            merged.append([px, py])
    return [(float(x), float(y)) for x, y in merged]

def compute_junctions_from_walls(walls, eps=6.0):
    """
    Fallback: usa los extremos de cada muro (w.end_points) como candidatos a junctions
    y los agrupa si están muy cerca.
    """
    cand = []
    for w in walls:
        try:
            (x1, y1), (x2, y2) = w.end_points
        except Exception:
            # por si algún muro no tiene bien seteados los extremos
            continue
        cand.append((x1, y1))
        cand.append((x2, y2))
    return _merge_points(cand, eps=eps)

def read_svg_size(svg_path: Path):
    root = ET.parse(svg_path).getroot()
    def _num(v):
        if v is None: return None
        try: return float(str(v).replace("px", "").strip())
        except: return None
    W = _num(root.attrib.get("width"))
    H = _num(root.attrib.get("height"))
    vb = root.attrib.get("viewBox")
    if (W is None or H is None) and vb:
        a = [float(x) for x in vb.split()]
        if len(a) == 4:
            if W is None: W = a[2]
            if H is None: H = a[3]
    if W is None or H is None:
        raise ValueError("No pude leer width/height del SVG.")
    return int(round(W)), int(round(H))


def clip_dict(hm, H, W):
    out = {}
    for k, pts in (hm or {}).items():
        buf = []
        for p in pts:
            # acepta (y,x) tuple/list o dict
            if isinstance(p, (tuple, list)):
                y, x = float(p[0]), float(p[1])
            elif isinstance(p, dict) and "y" in p and "x" in p:
                y, x = float(p["y"]), float(p["x"])
            else:
                # intenta (x,y)
                try:
                    x, y = float(p[0]), float(p[1])
                except:
                    continue
            if 0 <= y < H and 0 <= x < W:
                buf.append((y, x))
        out[k] = buf
    return out


def save_csv(path, rows, header=("y","x","class")):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def flatten(hm_dict):
    rows = []
    for cls, pts in (hm_dict or {}).items():
        for y, x in pts:
            rows.append((float(y), float(x), str(cls)))
    return rows


# ----------- rotaciones y resize (local) -----------
def rotate_points_dict(hm, H, W, angle):
    """ Rotación en sentido antihorario alrededor de la imagen. """
    if angle not in (0, 90, 180, 270):
        return hm, H, W
    out = {}
    for k, pts in (hm or {}).items():
        buf = []
        for y, x in pts:
            y, x = float(y), float(x)
            if angle == 0:
                ny, nx = y, x
            elif angle == 90:
                ny, nx = W - 1 - x, y
            elif angle == 180:
                ny, nx = H - 1 - y, W - 1 - x
            else:  # 270
                ny, nx = x, H - 1 - y
            buf.append((ny, nx))
        out[k] = buf
    # corrige H/W finales para 90/270
    if angle in (90, 270):
        H, W = W, H
    return out, H, W


def resize_pad_points_dict(hm, H, W, target_H, target_W):
    """ Mantiene aspect ratio, escala y centra con padding. """
    scale = min(target_H / H, target_W / W)
    new_h = int(round(H * scale))
    new_w = int(round(W * scale))
    top = (target_H - new_h) // 2
    left = (target_W - new_w) // 2

    out = {}
    for k, pts in (hm or {}).items():
        buf = []
        for y, x in pts:
            ny = y * scale + top
            nx = x * scale + left
            buf.append((ny, nx))
        out[k] = buf
    return out, target_H, target_W


# ------------------ core ------------------
def process_single(svg_path_str, out_dir_str, rotate=None, resize_to=None):
    svg_path = Path(svg_path_str)
    out_dir = Path(out_dir_str) if out_dir_str else svg_path.parent

    W, H = read_svg_size(svg_path)  # OJO: devuelve (W,H)
    # House suele esperar (H, W)
    house = House(str(svg_path), H, W)

    # intenta obtener diccionarios de puntos
    gethm = house.get_heatmap_dict

    if callable(gethm):
        junction = gethm("junction") or {}
        icon     = gethm("icon") or {}
        opening  = gethm("opening") or {}
    else:
        # Fallback vacíos si no existe la API
        junction, icon, opening = {}, {}, {}

    # clipping y fallback junctions
    junction = gethm("junction") or {}
    if not junction:
        try:
            j_points = compute_junctions_from_walls(house.walls, eps=6.0)
        except AttributeError:
            j_points = compute_junctions_from_walls(getattr(house, "Walls", []), eps=6.0)
        junction = {"points": j_points}
        print(f"[{svg_path.name}] juncs_fallback: {len(j_points)}")
    icon     = clip_dict(icon, H, W)
    opening  = clip_dict(opening, H, W)

    # rotación opcional (0/90/180/270)
    if rotate is not None:
        angle = int(rotate)
        junction, H, W = rotate_points_dict(junction, H, W, angle)
        icon,     H, W = rotate_points_dict(icon,     H, W, angle)
        opening,  H, W = rotate_points_dict(opening,  H, W, angle)
        junction = clip_dict(junction, H, W)
        icon     = clip_dict(icon, H, W)
        opening  = clip_dict(opening, H, W)

    # resize+padding opcional: "HxW", ej. "1024x1024"
    if resize_to:
        th, tw = map(int, resize_to.lower().split("x"))
        junction, H, W = resize_pad_points_dict(junction, H, W, th, tw)
        icon,     H, W = resize_pad_points_dict(icon,     H, W, th, tw)
        opening,  H, W = resize_pad_points_dict(opening,  H, W, th, tw)
        junction = clip_dict(junction, H, W)
        icon     = clip_dict(icon, H, W)
        opening  = clip_dict(opening, H, W)

    # exporta
    out_dir.mkdir(parents=True, exist_ok=True)
    j_rows = flatten(junction)
    i_rows = flatten(icon)
    o_rows = flatten(opening)
    save_csv(out_dir / "junctions.csv", j_rows)
    save_csv(out_dir / "icons.csv",     i_rows)
    save_csv(out_dir / "openings.csv",  o_rows)
    np.save(out_dir / "junctions.npy", np.array(j_rows, dtype=object))
    np.save(out_dir / "icons.npy",     np.array(i_rows, dtype=object))
    np.save(out_dir / "openings.npy",  np.array(o_rows, dtype=object))

    print(f"[OK] {svg_path} -> {out_dir}")
    print(f"[OK] HxW final: {H}x{W}")
    print(f"[OK] junctions: {len(j_rows)} | icons: {len(i_rows)} | openings: {len(o_rows)}")


def batch_run(glob_pattern, rotate=None, resize_to=None):
    svgs = sorted(glob.glob(glob_pattern))
    if not svgs:
        print(f"[WARN] No se encontraron SVGs con el patrón: {glob_pattern}")
        return
    for svg in svgs:
        out_dir = os.path.dirname(svg)  # misma carpeta del SVG
        try:
            process_single(svg, out_dir, rotate=rotate, resize_to=resize_to)
        except Exception as e:
            print(f"[WARN] Falló {svg}: {e}")


# ------------------ CLI ------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", help="Ruta al SVG (si se usa, la salida por defecto es su misma carpeta)")
    ap.add_argument("--out", default=None, help="Carpeta de salida (por defecto: misma carpeta del SVG)")
    ap.add_argument("--rotate", default=None, help="0 | 90 | 180 | 270")
    ap.add_argument("--resize_to", default=None, help='Formato \"HxW\", ej. 1024x1024')
    ap.add_argument(
        "--batch_glob",
        default="data/*/*/model_out.svg",
        help="Patrón glob para procesar múltiples SVGs (por defecto: data/*/model_out.svg)"
    )
    args = ap.parse_args()

    # Caso batch por defecto: procesa data/*/model_out.svg si NO se pasa --svg
    if not args.svg:
        print(f"[INFO] Modo batch usando patrón: {args.batch_glob}")
        batch_run(args.batch_glob, rotate=args.rotate, resize_to=args.resize_to)
    else:
        # Archivo único
        out_dir = args.out if args.out is not None else str(Path(args.svg).parent)
        process_single(args.svg, out_dir, rotate=args.rotate, resize_to=args.resize_to)


if __name__ == "__main__":
    main()
