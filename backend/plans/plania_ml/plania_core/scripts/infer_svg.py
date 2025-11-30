# plania_core/scripts/infer_svg.py
from __future__ import annotations
import os, argparse, json
from xml.dom import minidom
from collections import OrderedDict
import numpy as np
import cv2
import torch
from torch.amp import autocast
import torch.nn.functional as F

from plania_core.models.plania_net import PlaniaNet
from plania_core.postproc.svg_export import write_plan_svg
from plania_core.postproc.walls_vectorize import vectorize_wall_mask
from plania_core.postproc.walls_from_joints import walls_from_joints
from plania_core.geometry.svg_joints import detect_junctions_from_svg, junctions_to_heatmap

DEFAULT_REQ_ORDER = ["Bedroom","Kitchen","LivingRoom","Entry","Storage","Outdoor"]


def _strip_module_prefix(sd: dict) -> dict:
    """Quita 'module.' si el ckpt viene de DDP/DP."""
    if not sd:
        return sd
    needs_strip = any(k.startswith("module.") for k in sd.keys())
    if not needs_strip:
        return sd
    return OrderedDict((k.replace("module.", "", 1), v) for k, v in sd.items())


def _nms_pts_adapter(hm, thr: float, rad: int):
    """
    Wrapper para posibles cambios de firma en try_nms_peaks.
    """
    from plania_core.postproc.walls_from_joints import try_nms_peaks
    try:
        return try_nms_peaks(hm, thr=thr, min_dist=rad)
    except TypeError:
        try:
            return try_nms_peaks(hm, thr=thr, nms_radius=rad)
        except TypeError:
            return try_nms_peaks(hm, thr, rad)


def parse_req_order(s: str):
    if not s:
        return None
    order = [t.strip() for t in s.split(",") if t.strip()]
    return order if len(order) > 0 else None


def count_normalized_classes(piso_dict: dict):
    d = piso_dict.get("clases_normalizadas") or piso_dict.get("resumen") or {}
    name_map = {
        "Dormitorio": "Bedroom", "Dormitorios": "Bedroom",
        "Cocina": "Kitchen",
        "Sala": "LivingRoom", "Living": "LivingRoom",
        "Ingreso": "Entry", "Hall": "Entry",
        "Bodega": "Storage", "Closet": "Storage",
        "Exterior": "Outdoor", "Patio": "Outdoor", "Jardin": "Outdoor", "Terraza": "Outdoor",
    }
    out = {}
    for k, v in d.items():
        nk = name_map.get(k, k)
        try:
            out[nk] = out.get(nk, 0.0) + float(v)
        except Exception:
            pass
    return out


def build_req_vec_from_json(model_json_path: str, piso_idx: int, req_order: list[str]):
    with open(model_json_path, "r", encoding="utf-8") as f:
        mj = json.load(f)
    pisos = mj.get("Pisos", [])
    piso_d = pisos[piso_idx] if piso_idx < len(pisos) else {}
    counts = count_normalized_classes(piso_d)
    vec = [float(counts.get(c, 0.0)) for c in req_order]
    s = float(sum(vec))
    if s > 0:
        vec = [x / s for x in vec]
    return np.array(vec, dtype=np.float32)


def _svg_size(svg_path: str) -> tuple[int, int]:
    try:
        doc = minidom.parse(svg_path)
        svg = doc.getElementsByTagName("svg")[0]
        w = svg.getAttribute("width") or svg.getAttribute("viewBox").split()[-2]
        h = svg.getAttribute("height") or svg.getAttribute("viewBox").split()[-1]
        doc.unlink()
        return int(float(w)), int(float(h))
    except Exception:
        return 1024, 1024


def render_terrain_rgb(svg_path: str, out_size: int) -> np.ndarray:
    doc = minidom.parse(svg_path)
    W0, H0 = _svg_size(svg_path)
    canvas = np.zeros((H0, W0, 3), dtype=np.uint8)
    # Rellenamos polígonos (se puede ampliar a rect/path si lo necesitas)
    for g in doc.getElementsByTagName("g"):
        for poly in g.getElementsByTagName("polygon"):
            pts_attr = poly.getAttribute("points").strip()
            if not pts_attr:
                continue
            pts = []
            for pair in pts_attr.split():
                if "," not in pair:
                    continue
                x, y = pair.split(",")
                pts.append([float(x), float(y)])
            if len(pts) >= 3:
                pts = np.array(pts, dtype=np.float32)
                cv2.fillPoly(canvas, [pts.astype(np.int32)], (0, 128, 255))
    doc.unlink()
    H, W = canvas.shape[:2]
    scale = out_size / max(H, W)
    nh, nw = int(round(H * scale)), int(round(W * scale))
    img = cv2.resize(canvas, (nw, nh), interpolation=cv2.INTER_LINEAR)
    img = cv2.copyMakeBorder(img, 0, out_size - nh, 0, out_size - nw, cv2.BORDER_CONSTANT, value=0)
    return img


def render_terrain_gray(svg_path: str, out_size: int) -> np.ndarray:
    rgb = render_terrain_rgb(svg_path, out_size)
    return cv2.cvtColor(rgb, cv2.COLOR_BGR2GRAY)


def _softmax_wall_prob(seg_logits: torch.Tensor, wall_class_idx: int) -> np.ndarray:
    """
    Devuelve prob. de muro para C>=2 con softmax; para C=1, devuelve sigmoid.
    """
    if seg_logits.shape[1] == 1:
        return torch.sigmoid(seg_logits)[0, 0].float().cpu().numpy()
    probs = F.softmax(seg_logits, dim=1)
    wall_class_idx = int(np.clip(wall_class_idx, 0, seg_logits.shape[1] - 1))
    return probs[0, wall_class_idx].float().cpu().numpy()
def _save_png(path: str, arr):
    
    os.makedirs(os.path.dirname(path), exist_ok=True)
    a = arr
    if a.dtype != np.uint8:
        a = a.astype(np.float32)
        a = np.clip(a, 0, 1)
        a = (a * 255).astype(np.uint8)
    if a.ndim == 2:
        cv2.imwrite(path, a)
    elif a.ndim == 3 and a.shape[2] in (3,4):
        cv2.imwrite(path, a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample_dir", type=str, required=True, help="Carpeta con terreno.svg y model.json")
    ap.add_argument("--ckpt", type=str, default="ckpt/best.pt")
    ap.add_argument("--piso", type=int, default=0)
    ap.add_argument("--image_size", type=int, default=768)
    ap.add_argument("--out_svg", type=str, default="infer_model_out.svg")

    # Generación de muros
    ap.add_argument("--walls_from", type=str, default="mask", choices=["mask", "joints"],
                    help="Generar muros desde 'mask' (vectorize) o desde 'joints' (picos)")
    ap.add_argument("--joints_from_svg", action="store_true",
                    help="Usar juntas leídas de SVG (debug) en lugar del heatmap del modelo")

    # Depurar juntas dibujando segmentitos
    ap.add_argument("--show_joints", action="store_true",
                    help="Dibuja segmentitos cortos conectando picos de juntas (capa windows)")
    ap.add_argument("--show_joints_len", type=float, default=30.0,
                    help="Longitud máxima (px) para emparejar picos cercanos al depurar")

    # Umbrales y parámetros (más robustos)
    ap.add_argument("--threshold", type=float, default=0.5, help="Umbral prob para muro si C=1")
    ap.add_argument("--wall_thr", type=float, default=None, help="Override de --threshold")
    ap.add_argument("--skeletonize", action="store_true", help="Esqueletizar muros antes de Hough")
    ap.add_argument("--min_len", type=int, default=24, help="Hough minLineLength / Joint min distance")
    ap.add_argument("--max_gap", type=int, default=6, help="Hough maxLineGap")
    ap.add_argument("--ang_tol", type=float, default=8.0, help="Tolerancia angular para fusionar (grados)")
    ap.add_argument("--gap_tol", type=float, default=12.0, help="Tolerancia de gap para fusionar (px)")

    # Parámetros de juntas → muros
    ap.add_argument("--joint_thr", type=float, default=0.35, help="Umbral picos de juntas")
    ap.add_argument("--nms_radius", type=int, default=3, help="Radio NMS para picos")
    ap.add_argument("--axis_tol", type=float, default=6.0, help="Alineación Manhattan (px) para X/Y")
    ap.add_argument("--line_score_thr", type=float, default=0.35, help="Mínima media prob(muro) sobre el segmento")
    ap.add_argument("--no_mask_score", action="store_true", help="No usar prob. de muro para filtrar segmentos")

    # Modelo
    ap.add_argument("--in_ch", type=int, default=3, choices=[1, 3], help="Canales de entrada (coincidir con entrenamiento)")
    ap.add_argument("--seg_classes", type=int, default=2, help="1=binaria, 2+=multiclase")
    ap.add_argument("--wall_class_idx", type=int, default=1, help="Índice de clase 'wall' cuando C>=2 (softmax)")
    ap.add_argument("--req_order", type=str, default="", help="Orden de requisitos, ej: 'Bedroom,Kitchen,LivingRoom,Entry,Storage,Outdoor'")

    args = ap.parse_args()
    wall_thr = args.wall_thr if args.wall_thr is not None else args.threshold

    terreno_svg = os.path.join(args.sample_dir, "terreno.svg")
    model_json = os.path.join(args.sample_dir, "model.json")

    # ----------------- Cargar checkpoint -----------------
    ckpt = torch.load(args.ckpt, map_location="cpu")
    # Estado del modelo
    if isinstance(ckpt, dict) and "model" in ckpt and isinstance(ckpt["model"], dict):
        sd = ckpt["model"]
    elif isinstance(ckpt, dict) and "state_dict" in ckpt and isinstance(ckpt["state_dict"], dict):
        sd = ckpt["state_dict"]
    elif isinstance(ckpt, dict):
        # podría ser ya un state_dict plano
        sd = ckpt
    else:
        raise RuntimeError("Checkpoint no reconocido. Esperaba dict con 'model' o 'state_dict'.")

    sd = _strip_module_prefix(sd)

    # req_dim guardado o inferido
    req_in_ckpt = None
    for k, w in sd.items():
        if k.endswith("req_enc.net.0.weight") and hasattr(w, "shape"):
            req_in_ckpt = int(w.shape[1]); break
    if req_in_ckpt is None:
        req_in_ckpt = int(ckpt.get("req_dim", 0)) or None

    # req_order: CLI > meta > default
    user_order = parse_req_order(args.req_order)
    if user_order is not None:
        req_order = user_order
    elif isinstance(ckpt.get("meta"), dict) and "req_order" in ckpt["meta"]:
        req_order = list(ckpt["meta"]["req_order"])
    else:
        req_order = DEFAULT_REQ_ORDER

    if req_in_ckpt is not None and len(req_order) != req_in_ckpt:
        print(f"[warn] req_order len={len(req_order)} != ckpt req_dim={req_in_ckpt}. Ajustando.")
        if len(req_order) > req_in_ckpt:
            req_order = req_order[:req_in_ckpt]
        else:
            req_order = req_order + [f"_extra{i}" for i in range(req_in_ckpt - len(req_order))]

    # ----------------- Preparar entrada (imagen + req_vec) -----------------
    if args.in_ch == 3:
        img_np = render_terrain_rgb(terreno_svg, out_size=args.image_size)
        img_t = torch.from_numpy(img_np.transpose(2, 0, 1)).float().unsqueeze(0) / 255.0
    else:
        img_np = render_terrain_gray(terreno_svg, out_size=args.image_size)
        img_t = torch.from_numpy(img_np[None, ...]).float().unsqueeze(0) / 255.0

    req_vec = build_req_vec_from_json(model_json, args.piso, req_order)
    H, W = img_np.shape[:2]
    debug_dir = os.path.join(args.sample_dir, "_debug_infer")
    try:
        _save_png(os.path.join(debug_dir, "00_input.png"), img_np)
    except Exception:
        pass

    # ----------------- Modelo -----------------
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = PlaniaNet(
        in_ch=args.in_ch,
        req_dim=len(req_order),
        num_seg_classes=args.seg_classes,
        heatmap_channels=1,      # si el ckpt no tiene juntas, se verá en missing_keys y haremos fallback
        dropout=0.0,
        backbone="resnet34",
        heads={"wall_mask": 1, "joints": 1, "room_mask": 0},
    ).to(device)

    miss = model.load_state_dict(sd, strict=False)
    if len(miss.missing_keys) or len(miss.unexpected_keys):
        print("[info] load_state_dict: missing/unexpected:", {
            "missing": miss.missing_keys, "unexpected": miss.unexpected_keys
        })
    model.eval()

    req_t = torch.from_numpy(req_vec).float().unsqueeze(0)

    # ----------------- Inferencia -----------------
    dev = "cuda" if device.type == "cuda" else "cpu"
    with torch.inference_mode():
        with autocast(dev, enabled=(device.type == "cuda")):
            out = model(img_t.to(device), req_t.to(device))

        seg_logits = out.get("seg_logits", None)   # [1,C,h,w]
        heatmaps = out.get("heatmaps", None)       # [1,1,h,w] (si existe)

        if seg_logits is None:
            raise RuntimeError("El modelo no devolvió 'seg_logits'. Verifica la cabeza de segmentación en el ckpt.")

        seg_logits = F.interpolate(seg_logits, size=(H, W), mode="bilinear", align_corners=False)
        if heatmaps is not None:
            heatmaps = F.interpolate(heatmaps, size=(H, W), mode="bilinear", align_corners=False)
            try:
                _save_png(os.path.join(debug_dir, "20_heatmap.png"), heatmaps[0,0].clamp(0,1).cpu().numpy())
            except Exception:
                pass
    # Heatmap de juntas a usar (modelo o SVG)
    use_hm = None
    if args.joints_from_svg:
        svg_gt = os.path.join(args.sample_dir, "model_out.svg")
        if os.path.exists(svg_gt):
            juncs = detect_junctions_from_svg(svg_gt, H=H, W=W, eps_merge_px=4.0, ang_tol_deg=22.5)
            use_hm = junctions_to_heatmap(juncs, H=H, W=W, sigma=2.0, peak_radius=2)
        else:
            print("[warn] --joints_from_svg solicitado pero no existe model_out.svg → uso heatmap del modelo.")

    if use_hm is None and heatmaps is not None:
        use_hm = heatmaps[0, 0].clamp(0, 1).float().cpu().numpy()

    # ----------------- Probabilidad de muro (para scoring opcional) -----------------
    wall_prob_map = _softmax_wall_prob(seg_logits, args.wall_class_idx)

    # ----------------- Construcción de muros -----------------
    walls_px = []

    mode_used = args.walls_from
    if args.walls_from == "joints":
        if use_hm is None:
            print("[info] El ckpt no contiene 'heatmaps' → fallback a 'mask'.")
            if mode_used == "mask":
    # Umbralizar
                thr = np.percentile(wall_prob_map, 97)  # p.ej. 97–99
                wall_mask = (wall_prob_map >= thr).astype(np.uint8)*255


    # Debug rápido (sin import local)
                try:
                    print(f"[dbg] wall_prob_map stats: "
                        f"min={float(np.min(wall_prob_map)):.3f} "
                        f"max={float(np.max(wall_prob_map)):.3f} "
                        f"mean={float(np.mean(wall_prob_map)):.3f}")
                    _save_png(os.path.join(debug_dir, "10_wall_prob.png"), wall_prob_map)
                except Exception:
                    pass

                k = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
                wall_mask = cv2.morphologyEx(wall_mask, cv2.MORPH_CLOSE, k, iterations=1)

                walls_px = vectorize_wall_mask(
                    wall_mask,
                    skeletonize=args.skeletonize,
                    min_len=args.min_len,
                    max_gap=args.max_gap,
                    ang_tol=args.ang_tol,
                    gap_tol=args.gap_tol,
                    )
                try:
                    _save_png(os.path.join(debug_dir, "11_wall_mask.png"), wall_mask)
                except Exception:
                 pass
        else:
            # score de máscara opcional
            mask_for_score = None if args.no_mask_score else wall_prob_map

            walls_px = walls_from_joints(
                use_hm,
                mask_for_score,
                peak_thr=float(args.joint_thr),
                nms_radius=int(args.nms_radius),
                axis_tol=float(args.axis_tol),
                min_len=float(args.min_len),
                line_score_thr=float(args.line_score_thr),
                step_px=1.0,
                gap_tol=float(args.gap_tol),
            )

            if len(walls_px) == 0:
                print("[info] Sin muros desde juntas → fallback a vectorizar máscara.")
                mode_used = "mask"

    if mode_used == "mask":
        # Umbralizar
        if seg_logits.shape[1] == 1:
            wall_mask = (wall_prob_map >= float(wall_thr)).astype(np.uint8) * 255
        else:
    # ✔ Usar probabilidad explícita de la clase "wall"
            wall_mask = (wall_prob_map >= float(wall_thr)).astype(np.uint8) * 25
        try:
            
            print(f"[dbg] wall_prob_map stats: min={float(np.min(wall_prob_map)):.3f} "
                f"max={float(np.max(wall_prob_map)):.3f} mean={float(np.mean(wall_prob_map)):.3f}")
            _save_png(os.path.join(debug_dir, "10_wall_prob.png"), wall_prob_map)
        except Exception:
            pass

        k = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        wall_mask = cv2.morphologyEx(wall_mask, cv2.MORPH_CLOSE, k, iterations=1)

        walls_px = vectorize_wall_mask(
            wall_mask,
            skeletonize=args.skeletonize,
            min_len=args.min_len,
            max_gap=args.max_gap,
            ang_tol=args.ang_tol,
            gap_tol=args.gap_tol,
        )
        try:
            _save_png(os.path.join(debug_dir, "11_wall_mask.png"), wall_mask)
        except Exception:
            pass
    print(f"[infer] #segments={len(walls_px)} (mode={mode_used})")

    # ----------------- (Opcional) segmentitos “windows” desde juntas para depurar -----------------
    windows_px = None
    if args.show_joints:
        if use_hm is None:
            print("[warn] --show_joints activado pero no hay heatmap de juntas disponible.")
        else:
            pts_xy = _nms_pts_adapter(use_hm, thr=float(args.joint_thr), rad=int(args.nms_radius))
            windows_px = []
            if len(pts_xy) >= 2:
                pts_arr = np.array(pts_xy, dtype=np.float32)
                used = set()
                max_pair_dist = max(float(args.show_joints_len), float(args.min_len))
                for i in range(len(pts_arr)):
                    if i in used:
                        continue
                    d = np.sum((pts_arr - pts_arr[i]) ** 2, axis=1)
                    d[i] = 1e9
                    j = int(np.argmin(d))
                    dist = float(np.sqrt(d[j]))
                    if dist <= max_pair_dist:
                        windows_px.append((
                            (float(pts_arr[i, 0]), float(pts_arr[i, 1])),
                            (float(pts_arr[j, 0]), float(pts_arr[j, 1]))
                        ))
                        used.add(i); used.add(j)

    # ----------------- Export SVG -----------------
    write_plan_svg(
        out_path=args.out_svg, W=W, H=H,
        walls_px=walls_px, doors_px=None, windows_px=windows_px
    )
    print(f"[OK] SVG escrito en: {args.out_svg}")


if __name__ == "__main__":
    main()
