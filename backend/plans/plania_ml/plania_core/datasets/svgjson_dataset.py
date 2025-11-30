# plania_core/datasets/svgjson_dataset.py
from __future__ import annotations
import pandas as pd
from pathlib import Path
import json, csv
import numpy as np
import torch
from torch.utils.data import Dataset
import cv2
import xml.etree.ElementTree as ET
import os
import re

# Importaciones de otros módulos de tu proyecto
from plania_core.datasets.class_definitions import ROOM_NAME_TO_FINAL_ID, ICON_NAME_TO_FINAL_ID, ID_TO_ICON_NAME
from plania_core.geometry.svg_walls import rasterize_walls_from_svg, compute_scale_tx_ty
from plania_core.geometry.svg_joints import junctions_to_heatmap

# Constante para el vector de requisitos
CLASS_ORDER = ["Bedroom", "Kitchen", "LivingRoom", "Entry", "Storage", "Outdoor"]

# --- FUNCIONES AUXILIARES DE PARSEO Y RASTERIZACIÓN ---

def _parse_transform_matrix(transform_str: str | None) -> np.ndarray:
    """Parsea un atributo 'transform' de SVG (solo matrix) a una matriz numpy 3x3."""
    if not transform_str or not transform_str.startswith('matrix'):
        return np.identity(3)
    try:
        nums = [float(n) for n in re.findall(r"[-+]?\d*\.?\d+", transform_str)]
        if len(nums) == 6:
            a, b, c, d, e, f = nums
            return np.array([[a, c, e], [b, d, f], [0, 0, 1]])
    except Exception:
        pass
    return np.identity(3)

def _parse_svg_points(points_str: str, s: float, tx: float, ty: float, coord_order: str = 'xy') -> list:
    """Convierte string de puntos SVG a lista de coordenadas de imagen."""
    points = []
    if not points_str: return points
    for pair in points_str.strip().split(' '):
        if ',' in pair:
            try:
                vals = [float(v) for v in pair.split(',')]
                if len(vals) >= 2:
                    svg_coord1, svg_coord2 = vals[0], vals[1]
                    x_svg = svg_coord1 if coord_order == 'xy' else svg_coord2
                    y_svg = svg_coord2 if coord_order == 'xy' else svg_coord1
                    points.append([x_svg * s + tx, y_svg * s + ty])
            except (ValueError, IndexError): pass
    return points

def rasterize_rooms_from_svg(svg_path: str, H: int, W: int, class_map: dict, s: float, tx: float, ty: float) -> np.ndarray:
    """Rasteriza habitaciones y muros usando la escala y traslación proporcionadas."""
    mask = np.zeros((H, W), dtype=np.int32)
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
        # Dibuja habitaciones primero
        for elem in root.iter():
            if elem.tag.endswith('g') and 'Space' in elem.attrib.get('class', ''):
                room_type = elem.attrib['class'].replace('Space ', '').split(' ')[0]
                if room_type in class_map:
                    cid = class_map[room_type]
                    for poly in elem.iterfind('.//{*}polygon'):
                        pts = _parse_svg_points(poly.attrib.get('points'), s, tx, ty, coord_order='xy') # CubiCasa usa y,x para Spaces
                        if len(pts) > 2: cv2.fillPoly(mask, [np.array(pts, dtype=np.int32)], int(cid))
        # Dibuja muros/barandillas encima
        wall_id, rail_id = class_map.get("Wall"), class_map.get("Railing")
        for elem in root.iter():
            if elem.tag.endswith('g'):
                eid = elem.attrib.get('id', '')
                tid = wall_id if eid == "Wall" else rail_id if eid == "Railing" else None
                if tid:
                    for poly in elem.iterfind('.//{*}polygon'):
                        pts = _parse_svg_points(poly.attrib.get('points'), s, tx, ty, coord_order='xy') # Muros usan x,y
                        if len(pts) > 2: cv2.fillPoly(mask, [np.array(pts, dtype=np.int32)], int(tid))
    except Exception as e: print(f"Advertencia (rooms): {e}")
    return mask

def rasterize_icons_from_svg(svg_path: str, H: int, W: int, class_map: dict, s: float, tx: float, ty: float) -> np.ndarray:
    """Versión robusta que maneja transformaciones anidadas."""
    mask = np.zeros((H, W), dtype=np.int32)
    M_global = np.array([[s, 0, tx], [0, s, ty], [0, 0, 1]])
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
        def traverse_and_draw(element, current_transform):
            local_matrix = _parse_transform_matrix(element.attrib.get('transform'))
            M = current_transform @ local_matrix
            cls_attr, id_attr, icon_name = element.attrib.get('class', ''), element.attrib.get('id', ''), None
            if 'FixedFurniture' in cls_attr:
                parts = cls_attr.strip().split(' '); icon_name = parts[1].split('_')[0] if len(parts) > 1 else None
            elif id_attr in ['Door', 'Window']: icon_name = id_attr
            if icon_name and icon_name in class_map:
                class_id = int(class_map[icon_name])
                for child in element:
                    if child.tag.endswith('polygon'):
                        points_str = child.attrib.get('points', ''); points_local = []
                        for pair in points_str.split(' '):
                            if ',' in pair:
                                try: points_local.append([float(v) for v in pair.split(',')] + [1])
                                except: continue
                        if len(points_local) >= 3:
                            points_global = (M @ np.array(points_local).T).T
                            cv2.fillPoly(mask, [points_global[:, :2].astype(np.int32)], class_id)
            for child in element:
                if child.tag.endswith('g'): traverse_and_draw(child, M)
        for child in root:
            if child.tag.endswith('g'): traverse_and_draw(child, M_global)
    except Exception as e: print(f"Advertencia (icons): {e}")
    return mask

def _csv_read_rows(path: Path) -> list[dict]:
    rows = []
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8", errors='ignore') as f:
                reader = csv.DictReader(f)
                for r in reader: rows.append({k.strip(): v.strip() for k, v in r.items()})
        except: pass
    return rows

def _to_float(x):
    try: return float(str(x).strip().replace(",", "."))
    except (ValueError, TypeError): return None

def _xy_to_hw(x: float, y: float, s: float, tx: float, ty: float, H: int, W: int) -> tuple[int,int]:
    xi = int(round(np.clip(x * s + tx, 0, W - 1)))
    yi = int(round(np.clip(y * s + ty, 0, H - 1)))
    return yi, xi

def _junctions_from_csv(csv_path: Path, H: int, W: int, s: float, tx: float, ty: float) -> list[tuple[int,int]]: 
    rows = _csv_read_rows(csv_path)
    if not rows: return []
    header, out = list(rows[0].keys()), []
    x_col = next((c for c in ['x', 'X', 'cx', 'col'] if c in header), None)
    y_col = next((c for c in ['y', 'Y', 'cy', 'row'] if c in header), None)
    if not (x_col and y_col): return []
    for r in rows:
        x_val, y_val = _to_float(r.get(x_col)), _to_float(r.get(y_col))
        if x_val is not None and y_val is not None:
            out.append(_xy_to_hw(y_val, x_val, s, tx, ty, H, W))
    return out

def generate_multi_channel_heatmaps(H: int, W: int, junc_csv_path: Path, icon_csv_path: Path, s: float, tx: float, ty: float, sigma: float, radius: int) -> np.ndarray:
    heatmaps = np.zeros((2, H, W), dtype=np.float32)
    wall_junctions = _junctions_from_csv(junc_csv_path, H, W, s, tx, ty)
    if wall_junctions: heatmaps[0] = junctions_to_heatmap(wall_junctions, H, W, sigma, radius)
    icon_centers = _junctions_from_csv(icon_csv_path, H, W, s, tx, ty)
    if icon_centers: heatmaps[1] = junctions_to_heatmap(icon_centers, H, W, sigma, radius)
    return heatmaps

def _read_json(p: Path) -> dict:
    try: return json.loads(p.read_text(encoding="utf-8"))
    except: return {}

def _normalize_req_vector(jdata: dict) -> np.ndarray:
    counts = {} # Tu lógica de _extract_room_counts puede ir aquí si es compleja
    if "requirements" in jdata: counts = jdata["requirements"]
    vec = np.array([float(counts.get(k, 0.0)) for k in CLASS_ORDER], dtype=np.float32)
    s = vec.sum()
    return vec / s if s > 0 else vec

# ---------------------------------------------------------------------
#  Clase del Dataset Principal
# ---------------------------------------------------------------------
class SvgJsonFloorDataset(Dataset):
    def __init__(self, root="data/train", H=512, W=512, require_gt=True,
                 heads=("room_seg", "icon_seg", "joints"), out_channels=3,
                 joints_gt_mode="csv", hm_sigma=2.0, hm_peak_radius=2, **kwargs):
        super().__init__()
        self.root = Path(root)
        self.H, self.W = int(H), int(W)
        self.require_gt = bool(require_gt)
        self.heads = set(heads)
        self.out_channels = int(out_channels)
        self.joints_gt_mode = joints_gt_mode # joints_gt_mode ya no se usa, pero se mantiene por compatibilidad
        self.hm_sigma = hm_sigma
        self.hm_peak_radius = hm_peak_radius
        self.samples = []
        if self.root.exists():
            for d in sorted(self.root.iterdir()):
                if d.is_dir() and (d/"terreno.svg").exists():
                     if not self.require_gt or (d/"model_out.svg").exists():
                        self.samples.append(d)

    def __len__(self) -> int: return len(self.samples)

    def __getitem__(self, idx: int):
        d = self.samples[idx]
        H, W = self.H, self.W
        
        # --- ENTRADAS DEL MODELO ---
        terreno_svg = d/"terreno.svg"
        
        # 1. Escala Unificada: se calcula a partir del terreno.svg y se usa para TODO.
        s, tx, ty = compute_scale_tx_ty(terreno_svg, H, W)

        # 2. Imagen de Entrada
        img_gray = rasterize_walls_from_svg(str(terreno_svg), W=W, H=H, stroke_px=5)
        img_f = (img_gray.astype(np.float32) / 255.0)
        image_t = torch.from_numpy(np.stack([img_f]*self.out_channels, axis=0))
        
        # 3. Vector de Requisitos
        req_vec = _normalize_req_vector(_read_json(d/"model.json"))
        
        batch = {"image": image_t, "req": torch.from_numpy(req_vec)}

        if self.require_gt:
            model_out = d/"model_out.svg"
            
            # --- ETIQUETAS (GROUND TRUTH) ---
            
            # GT para Habitaciones y Muros
            if "room_seg" in self.heads:
                mask = rasterize_rooms_from_svg(str(model_out), H, W, ROOM_NAME_TO_FINAL_ID, s, tx, ty)
                batch["room_seg_target"] = torch.from_numpy(mask).long()

            # GT para Iconos con formas
            if "icon_seg" in self.heads:
                icon_mask = rasterize_icons_from_svg(str(model_out), H, W, ICON_NAME_TO_FINAL_ID, s, tx, ty)
                batch["icon_seg_target"] = torch.from_numpy(icon_mask).long()

            # GT para Juntas y Puntos Clave (Heatmap Multi-Canal)
            if "joints" in self.heads:
                heatmaps = generate_multi_channel_heatmaps(
                    H, W,
                    junc_csv_path=d/"junctions.csv",
                    icon_csv_path=d/"icons.csv",
                    s=s, tx=tx, ty=ty, # Usando la escala unificada
                    sigma=self.hm_sigma,
                    radius=self.hm_peak_radius
                )
                batch["heatmaps"] = torch.from_numpy(heatmaps)

        return batch