# backend/plans/plania_ml/plania_analisis_ml/exports/svg_export_plania.py
# -*- coding: utf-8 -*-

"""
Modulo utilitario para:
1) Unir predicciones por tiles (corrigiendo offsets).
2) Convertir un label map global a mascaras binarias por clase.
3) Extraer contornos simplificados y exportar un SVG estructurado.
Requisitos: numpy, opencv-python
"""

import numpy as np
import cv2
from xml.etree.ElementTree import Element, SubElement, tostring

# ===== Estilos por tipo de elemento en el SVG =====
CLASS_STYLE_MAP = {
    'Space':  {'fill':'#ffffff', 'stroke':'#ffffff', 'style':"fill-opacity:1; stroke-opacity:1; stroke-width:0.2;"},
    'Wall':   {'fill':'#000000', 'stroke':'#000000', 'style':"fill-opacity:1; stroke-opacity:1; stroke-width:0.2;"},
    'Door':   {'fill':'#ffffff', 'stroke':'#000000', 'style':"fill-opacity:1; stroke-opacity:1; stroke-width:1;"},
    'Window': {'fill':'#f0f0ff', 'stroke':'#000000', 'style':"fill-opacity:1; stroke-opacity:1; stroke-width:1;"},
}

# ===== 1) Unir tiles a un canvas global (corrigiendo offsets) =====

def stitch_from_label_tiles(label_tiles, tile_origins, out_shape, mode='overwrite'):
    """
    Une tiles de etiquetas (int32) al canvas global respetando offsets.
    - label_tiles: lista de np.ndarray (th, tw) de enteros (etiquetas).
    - tile_origins: lista de (y0, x0) (misma longitud que label_tiles).
    - out_shape: (H, W) del canvas global.
    - mode: 'overwrite' (rapido) o 'keep' (no sobrescribe si ya hay etiqueta != 0).
    Retorna: label_map (H, W) int32
    """
    H, W = out_shape
    canvas = np.zeros((H, W), dtype=np.int32)
    for tile, (y0, x0) in zip(label_tiles, tile_origins):
        th, tw = tile.shape[:2]
        ys, xs = slice(y0, y0+th), slice(x0, x0+tw)
        if mode == 'overwrite':
            canvas[ys, xs] = tile.astype(np.int32)
        elif mode == 'keep':
            mask = (canvas[ys, xs] == 0)
            canvas[ys, xs][mask] = tile.astype(np.int32)[mask]
        else:
            raise ValueError("mode debe ser 'overwrite' o 'keep'")
    return canvas

def stitch_from_prob_tiles(prob_tiles, tile_origins, out_shape):
    """
    Une tiles de probabilidades/logits (C, th, tw) acumulandolas y hace argmax al final.
    - prob_tiles: lista de np.ndarray (C, th, tw) (float32/float64)
    - tile_origins: lista de (y0, x0)
    - out_shape: (H, W)
    Retorna: label_map (H, W) int32
    """
    C = prob_tiles[0].shape[0]
    H, W = out_shape
    acc = np.zeros((C, H, W), dtype=np.float32)
    for prob, (y0, x0) in zip(prob_tiles, tile_origins):
        _, th, tw = prob.shape
        ys, xs = slice(y0, y0+th), slice(x0, x0+tw)
        acc[:, ys, xs] += prob.astype(np.float32)
    label_map = acc.argmax(axis=0).astype(np.int32)
    return label_map

# ===== 2) Label map -> mascaras por clase =====

def labelmap_to_masks(label_map, class_ids):
    """
    Convierte un label_map (H,W) a dict {class_id: (H,W) uint8} binaria (0/255).
    - class_ids: iterable de ids de clase presentes/esperadas.
    """
    masks = {}
    for cid in class_ids:
        bin_mask = (label_map == cid).astype(np.uint8) * 255
        masks[cid] = bin_mask
    return masks

# ===== 3) Contornos simplificados =====

def contours_from_mask(mask, eps_ratio=0.01, min_area=80, round_decimals=1, morphology=True):
    """
    Extrae contornos simplificados de una mascara binaria (0/255).
    - eps_ratio: porcentaje del perimetro para approxPolyDP (0.01 ~ 1%).
    - min_area: descarta contornos con area menor.
    - round_decimals: redondea coordenadas para estabilizar/compactar.
    - morphology: aplica close y luego open con kernel 3x3 para suavizar bordes.
    Retorna: lista de contornos (np.ndarray Nx1x2 float32) ya simplificados y redondeados.
    """
    m = mask.copy()
    if morphology:
        k = np.ones((3,3), np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k, iterations=1)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k, iterations=1)
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    polys = []
    for c in cnts:
        area = cv2.contourArea(c)
        if area < min_area:
            continue
        peri = cv2.arcLength(c, True)
        eps = eps_ratio * peri
        approx = cv2.approxPolyDP(c, eps, True)
        approx = np.round(approx, round_decimals).astype(np.float32)
        polys.append(approx)
    return polys

# ===== 4) Construccion del SVG estructurado =====

def build_svg_root(width, height):
    svg = Element('svg', {
        'xmlns': 'http://www.w3.org/2000/svg',
        'version': '1.1',
        'id': 'temp',
        'width': str(width),
        'height': str(height),
        'viewBox': f"0 0 {width} {height}"
    })
    SubElement(svg, 'defs')
    g_model = SubElement(svg, 'g', {'id':'Model', 'class':'Model v1-1'})
    g_floor = SubElement(g_model, 'g', {'class':'Floor'})
    g_floor1 = SubElement(g_floor, 'g', {'id':'Floor-1', 'class':'Floorplan Floor-1'})
    return svg, g_floor1

def add_polygons_group(parent, main_class, sub_class, style_map, polygons):
    attrs = style_map.get(main_class, {'fill':'#ffffff','stroke':'#000000','style':'stroke-width:0.2;'})
    g = SubElement(parent, 'g', {
        'class': f"{main_class} {sub_class}",
        'fill': attrs['fill'],
        'stroke': attrs['stroke'],
        'style': attrs['style']
    })
    for pts in polygons:
        SubElement(g, 'polygon', {'points': pts})
    return g

def contours_to_points_attr(contour):
    # contour: (N,1,2)
    return " ".join([f"{float(x)},{float(y)}" for [[x, y]] in contour])

def export_svg_from_labelmap(label_map, class_map_svg, width, height,
                             style_map=CLASS_STYLE_MAP,
                             eps_ratio=0.01, min_area=80, round_decimals=1,
                             morphology=True):
    """
    Exporta un SVG siguiendo la estructura pedida.
    - label_map: (H,W) int32
    - class_map_svg: dict {class_id: ('Space','LivingRoom') ...}
    - width, height: dimensiones reales del raster (coinciden con viewBox)
    Parametros de simplificacion: eps_ratio, min_area, round_decimals, morphology
    Retorna: string con XML del SVG (UTF-8) con cabecera.
    """
    svg, g_floor1 = build_svg_root(width, height)

    # Agrupar contornos por (main_class, sub_class)
    grouped = {}
    class_ids = sorted(class_map_svg.keys())
    for cid in class_ids:
        mask = (label_map == cid).astype(np.uint8) * 255
        polys = contours_from_mask(mask, eps_ratio, min_area, round_decimals, morphology)
        if not polys:
            continue
        main_class, sub_class = class_map_svg[cid]
        pts_list = [contours_to_points_attr(p) for p in polys]
        grouped.setdefault((main_class, sub_class), []).extend(pts_list)

    # Render de grupos
    for (main_class, sub_class), pts_group in grouped.items():
        add_polygons_group(g_floor1, main_class, sub_class, style_map, pts_group)

    xml = tostring(svg, encoding='utf-8').decode('utf-8')
    return f"<?xml version='1.0' encoding='utf-8'?>\n{xml}"

# ===== 5) Doc y ejemplos de uso =====

if __name__ == '__main__':
    print('Este modulo provee utilidades para exportar SVGs. Importalo y usa las funciones documentadas.')
