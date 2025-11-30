# plania_core/datasets/svg_json_dataset.py
from __future__ import annotations
from typing import List, Dict, Tuple, Optional
import os, json, math, random
import numpy as np
import cv2
from xml.dom import minidom
import torch
from torch.utils.data import Dataset
from plania_core.utils.class_maps import requirement_from_json, seg_num_classes
from plania_core.utils.heatmap import stack_multi_channel_heatmaps
from plania_core.datasets.aug import build_train_aug, build_val_aug
from plania_core.utils.targets import wall_mask_from_svg, joints_heatmap_from_walls,extract_line_segments,line_heatmap_from_segments
import re
import statistics as _stats
from pathlib import Path
import xml.etree.ElementTree as ET


_NUMERIC_RE = re.compile(r"^\s*[\d]+([.,]\d+)?\s*(m|cm|mm|°|deg)?\s*$", re.IGNORECASE)
CLASS_ORDER = ["Bedroom","Kitchen","LivingRoom","Entry","Storage","Outdoor"]  # adapta a tus necesidades

def _read_json(p: Path):
    return json.loads(Path(p).read_text(encoding="utf-8"))

def _normalize_req_vector(jdata: dict):
    piso = jdata.get("Pisos",[{}])[0]
    resumen = piso.get("clases_normalizadas", piso.get("resumen", {}))
    vec = np.zeros((len(CLASS_ORDER),), dtype=np.float32)
    for i, k in enumerate(CLASS_ORDER):
        vec[i] = float(resumen.get(k, 0))
    # opcional: normalización
    total = vec.sum()
    if total > 0:
        vec = vec / total
    return vec

def _compute_scale_tx_ty(svg_path: Path, H: int, W: int):
    # usa viewBox, si no: fallback a bbox 0..W,0..H
    tree = ET.parse(str(svg_path))
    root = tree.getroot()
    vb = root.attrib.get("viewBox")
    if vb:
        x, y, w, h = [float(v) for v in vb.split()]
    else:
        x, y, w, h = 0.0, 0.0, float(W), float(H)
    # fit a HxW manteniendo escala isotrópica
    sx = W / w; sy = H / h
    s = min(sx, sy)
    tx = -x * s + (W - w * s) * 0.5
    ty = -y * s + (H - h * s) * 0.5
    return s, tx, ty

def _raster_terreno(svg_path: Path, H: int, W: int):
    # rasteriza contorno básico: si no tienes outline, devolvemos lienzo vacío (el modelo aprenderá desde req + otros cues)
    img = np.zeros((H, W), dtype=np.uint8)
    # (opcional) podrías rellenar el “terreno” si tienes polígonos de borde
    return img
def _validate_terrain_polygon(svg_path: str) -> Tuple[bool, str]:
    """Valida que el polígono de terreno sea válido para generar planos"""
    doc, floor_g = _parse_floor_group(svg_path)
    polys = _collect_polygons(floor_g)
    
    if not polys:
        return False, "No hay polígonos de terreno"
    
    main_poly = polys[0]
    area, perim = _poly_area_perim(main_poly)
    
    # Validaciones críticas
    if area < 20.0:  # Área mínima en píxeles^2
        return False, f"Área de terreno insuficiente: {area}"
    
    if _compactness(area, perim) < 0.1:
        return False, "Terreno demasiado irregular"
    
    # Verificar convexidad aproximada
    hull = cv2.convexHull(main_poly)
    hull_area = cv2.contourArea(hull)
    if area / hull_area < 0.7:
        return False, "Terreno demasiado cóncavo"
    
    return True, "Válido"
def _tf_point(p, s, tx, ty):
    x, y = p
    return (x * s + tx, y * s + ty)

def _tf_line(line, s, tx, ty):
    x1, y1, x2, y2 = line
    x1, y1 = _tf_point((x1, y1), s, tx, ty)
    x2, y2 = _tf_point((x2, y2), s, tx, ty)
    return (x1, y1, x2, y2)

def _tf_poly(poly_np, s, tx, ty):
    P = poly_np.copy().astype(np.float32)
    P[:, 0] = P[:, 0] * s + tx
    P[:, 1] = P[:, 1] * s + ty
    return P
def _extract_texts(svg_path: str, limit: int = 500):
    doc = minidom.parse(svg_path)
    texts=[]
    for t in doc.getElementsByTagName("text"):
        s = "".join(n.data for n in t.childNodes if n.nodeType==n.TEXT_NODE).strip()
        x = float(t.getAttribute("x") or 0); y = float(t.getAttribute("y") or 0)
        if s:
            texts.append((s, x, y))
        if len(texts)>=limit: break
    doc.unlink()
    return texts

def _poly_area_perim(pts: np.ndarray):
    area=0.0; perim=0.0
    for i in range(len(pts)):
        x1,y1=pts[i]; x2,y2=pts[(i+1)%len(pts)]
        area += x1*y2 - x2*y1
        perim += float(np.hypot(x2-x1, y2-y1))
    area=abs(area)/2.0
    return area, perim

def _compactness(area: float, perim: float):
    # 4πA / P^2 -> cercano a 1 para formas compactas (círculo/cuadrado). Muy bajo = alargado / “regla”.
    if perim <= 1e-6: return 0.0
    return float((4.0*np.pi*area)/(perim*perim))

def _room_polygons_filtered(svg_path: str, out_h: int, out_w: int, cfg: dict):
    """
    Extrae polígonos del Floor-1 y aplica filtros:
      - área mínima relativa (percentil/mediana)
      - compacidad mínima
      - distancia a textos “numéricos” (posibles cotas), para excluir polígonos de cota/etiqueta
    """
    doc, floor_g = _parse_floor_group(svg_path)
    polys_raw = _collect_polygons(floor_g)
    texts = _extract_texts(svg_path, limit=800)
    text_pts = np.array([[tx,ty] for (_,tx,ty) in texts], dtype=np.float32) if texts else np.zeros((0,2), np.float32)

    # stats de área para umbral relativo
    areas=[]
    for P in polys_raw:
        a,_ = _poly_area_perim(P)
        areas.append(a)
    area_med = float(np.median(areas)) if areas else 0.0
    area_thr = max(cfg.get("min_area_px", 64.0), cfg.get("min_area_rel", 0.1)*area_med)

    out = np.zeros((out_h, out_w), dtype=np.uint8)
    for P in polys_raw:
        a, per = _poly_area_perim(P)
        if a < area_thr: 
            continue
        comp = _compactness(a, per)
        if comp < cfg.get("min_compactness", 0.02):
            # muy alargado (probables líneas de cota o flechas)
            continue
        # distancia a textos "numéricos"
        if text_pts.shape[0] > 0:
            # centroid
            cx = float(np.mean(P[:,0])); cy = float(np.mean(P[:,1]))
            dists = np.hypot(text_pts[:,0]-cx, text_pts[:,1]-cy)
            near_ids = np.where(dists <= cfg.get("text_near_px", 20.0))[0]
            if len(near_ids) > 0:
                # si la mayoría de textos cercanos parecen numéricos (dimensiones), descartamos
                numeric_hits = 0
                for k in near_ids:
                    s = texts[k][0]
                    if _NUMERIC_RE.match(s):
                        numeric_hits += 1
                if numeric_hits >= max(1, len(near_ids)//2):
                    continue

        cv2.fillPoly(out, [P.astype(np.int32)], 255)

    doc.unlink()
    return out
def _read_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def _list_sample_dirs(split_dir: str) -> List[str]:
    # Un sample es una carpeta con {terreno.svg, model.json, model_out.svg}
    out = []
    for name in sorted(os.listdir(split_dir)):
        d = os.path.join(split_dir, name)
        if not os.path.isdir(d): 
            continue
        has_all = all(os.path.exists(os.path.join(d, f)) for f in ["terreno.svg","model.json","model_out.svg"])
        if has_all:
            out.append(d)
    return out

def _svg_size(svg_path: str):
    doc = minidom.parse(svg_path)
    svg = doc.getElementsByTagName("svg")[0]
    # lee width/height o viewBox
    w = svg.getAttribute("width")
    h = svg.getAttribute("height")
    vb = svg.getAttribute("viewBox")
    doc.unlink()

    def _to_float(s):
        try:
            return float(str(s).replace("px","").strip())
        except:
            return None

    W = _to_float(w); H = _to_float(h)
    if (W is None or H is None) and vb:
        # viewBox: minx miny width height
        parts = [p for p in vb.replace(",", " ").split() if p]
        if len(parts) == 4:
            W = float(parts[2]); H = float(parts[3])
    if W is None or H is None:
        # último recurso
        W = H = 1024.0
    return int(round(W)), int(round(H))

def _render_terrain_rgb(svg_path: str, out_size: int):
    doc = minidom.parse(svg_path)
    W, H = _svg_size(svg_path)
    canvas = np.zeros((H, W, 3), dtype=np.uint8)

    # pinta polígonos de terreno (ajusta si tus grupos/clases difieren)
    for g in doc.getElementsByTagName("g"):
        for poly in g.getElementsByTagName("polygon"):
            pts_attr = poly.getAttribute("points").strip()
            if not pts_attr:
                continue
            pts = []
            for pair in pts_attr.split():
                x, y = pair.split(",")
                pts.append([float(x), float(y)])
            pts = np.array(pts, dtype=np.float32)
            cv2.fillPoly(canvas, [pts.astype(np.int32)], (0, 128, 255))
    doc.unlink()

    # resize + pad a cuadrado out_size
    scale = float(out_size) / float(max(H, W))
    nh, nw = int(round(H * scale)), int(round(W * scale))
    img = cv2.resize(canvas, (nw, nh), interpolation=cv2.INTER_LINEAR)
    pad_h = out_size - nh
    pad_w = out_size - nw
    img = cv2.copyMakeBorder(img, 0, pad_h, 0, pad_w, cv2.BORDER_CONSTANT, value=0)
    tx = 0.0; ty = 0.0  # por ahora no desplazamos, solo escalamos
    return img, scale, tx, ty

def _collect_lines(svg_group: minidom.Element) -> List[Tuple[float,float,float,float]]:
    lines = []
    for l in svg_group.getElementsByTagName("line"):
        try:
            x1 = float(l.getAttribute("x1")); y1 = float(l.getAttribute("y1"))
            x2 = float(l.getAttribute("x2")); y2 = float(l.getAttribute("y2"))
            lines.append((x1,y1,x2,y2))
        except Exception: 
            continue
    return lines

def _collect_texts(svg_group: minidom.Element) -> List[Tuple[str, float, float]]:
    texts = []
    for t in svg_group.getElementsByTagName("text"):
        try:
            x = float(t.getAttribute("x")); y = float(t.getAttribute("y"))
        except Exception:
            x, y = 0.0, 0.0
        content = "".join(n.data for n in t.childNodes if n.nodeType==n.TEXT_NODE).strip()
        if content:
            texts.append((content, x, y))
    return texts

def _parse_model_out(svg_path: str) -> Dict:
    """Extrae líneas (muros/aperturas candidatos) y etiquetas de texto del Floor-1 (si existe)."""
    doc = minidom.parse(svg_path)
    # Usa 'Floor-1' si existe; si no, toma el primer <g>
    floor_g = None
    for g in doc.getElementsByTagName("g"):
        if g.getAttribute("id") == "Floor-1":
            floor_g = g
            break
    if floor_g is None:
        gs = doc.getElementsByTagName("g")
        floor_g = gs[0] if gs else doc
    lines = _collect_lines(floor_g)
    texts = _collect_texts(floor_g)
    doc.unlink()
    return {"lines": lines, "texts": texts}

def _rasterize_walls_from_lines(lines, out_h: int, out_w: int, thickness: int = 6) -> np.ndarray:
    mask = np.zeros((out_h, out_w), dtype=np.uint8)
    for (x1,y1,x2,y2) in lines:
        cv2.line(mask, (int(round(x1)), int(round(y1))), (int(round(x2)), int(round(y2))), 255, thickness=thickness)
    return mask
def _collect_polygons(svg_group) -> list[np.ndarray]:
    polys = []
    for poly in svg_group.getElementsByTagName("polygon"):
        points_attr = poly.getAttribute("points").strip()
        if not points_attr:
            continue
        pts=[]
        for pair in points_attr.split():
            x, y = pair.split(",")
            pts.append([float(x), float(y)])
        if len(pts) >= 3:
            polys.append(np.array(pts, dtype=np.float32))
    return polys

def _parse_floor_group(svg_path: str):
    doc = minidom.parse(svg_path)
    floor_g = None
    for g in doc.getElementsByTagName("g"):
        if g.getAttribute("id") == "Floor-1":
            floor_g = g
            break
    if floor_g is None:
        gs = doc.getElementsByTagName("g")
        floor_g = gs[0] if gs else doc
    return doc, floor_g

def _rooms_mask_from_polygons(svg_path: str, out_h: int, out_w: int, s: float = 1.0, tx: float = 0.0, ty: float = 0.0):
    doc, floor_g = _parse_floor_group(svg_path)
    polys = _collect_polygons(floor_g)
    mask = np.zeros((out_h, out_w), dtype=np.uint8)
    for P in polys:
        Pt = _tf_poly(P, s, tx, ty)
        cv2.fillPoly(mask, [Pt.astype(np.int32)], 255)
    doc.unlink()
    return mask

def _junction_points_from_lines(lines, dedup_radius: float = 4.0) -> List[Tuple[float,float]]:
    # Junta extremos de líneas y de intersecciones simples
    pts = []
    for (x1,y1,x2,y2) in lines:
        pts.append((x1,y1)); pts.append((x2,y2))
    # Deduplicación por cuadrícula
    if not pts: return []
    grid = {}
    for (x,y) in pts:
        gx, gy = int(round(x/dedup_radius)), int(round(y/dedup_radius))
        if (gx,gy) not in grid:
            grid[(gx,gy)] = (x,y)
    return list(grid.values())

class SvgJsonFloorDataset(Dataset):
    def __init__(self, root="data/train", H=512, W=512,
                 require_gt=True, heads=("wall_mask","joints"),
                 out_channels: int = 3):   # <-- NUEVO
        self.root = Path(root)
        self.H, self.W = H, W
        self.require_gt = require_gt
        self.heads = set(heads)
        self.out_channels = int(out_channels)  # <-- NUEVO
        self.samples = []
        for d in sorted(self.root.iterdir()):
            if not d.is_dir(): continue
            base_ok = (d/"terreno.svg").exists() and (d/"model.json").exists()
            gt_ok   = (d/"model_out.svg").exists()
            if base_ok and ((require_gt and gt_ok) or (not require_gt)):
                self.samples.append(d)

    def __getitem__(self, idx):
        d = self.samples[idx]
        terreno = d/"terreno.svg"
        mjson   = d/"model.json"
        model_out = d/"model_out.svg"

        H, W = self.H, self.W
        scale, tx, ty = _compute_scale_tx_ty(terreno, H, W)

        # imagen entrada en 1 canal (como ya lo tenías)
        img = _raster_terreno(terreno, H, W)              # (H,W) uint8
        image_t = torch.from_numpy(img[None, ...].astype(np.float32)) / 255.0  # (1,H,W) float

        # --- NUEVO: si el modelo quiere 3ch, repetimos el canal ---
        if self.out_channels == 3 and image_t.shape[0] == 1:
            image_t = image_t.repeat(3, 1, 1)            # (3,H,W)

        # vector requisitos + targets como ya tenías...
        req_vec = _normalize_req_vector(_read_json(mjson))
        req_t   = torch.from_numpy(req_vec.astype(np.float32))

        batch = {
            "image": image_t,    # (C,H,W) con C=1 o 3
            "req": req_t,
            "meta": {"scale": float(scale), "tx": float(tx), "ty": float(ty), "H": H, "W": W, "case_dir": str(d)}
        }

        if self.require_gt:
            if "wall_mask" in self.heads:
                wall = wall_mask_from_svg(model_out, H, W, scale, tx, ty, thickness=3)
                batch["seg_target"] = torch.from_numpy(wall.astype(np.int64))
            if "joints" in self.heads:
                hm = joints_heatmap_from_walls(model_out, H, W, scale, tx, ty, sigma=2.0, peak_radius=2)
                batch["heatmaps"] = torch.from_numpy(hm[None, ...].astype(np.float32))
        return batch