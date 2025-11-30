# plania_core/utils/svg_pre.py
from __future__ import annotations
import json, re
from pathlib import Path
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

ROOM_NAME_MAP = {
    # normalización mínima; expándela a tu gusto
    "Bedroom":"Bedroom","Dormitorio":"Bedroom","Dormitorios":"Bedroom",
    "Kitchen":"Kitchen","Cocina":"Kitchen",
    "Living":"LivingRoom","LivingRoom":"LivingRoom","Sala":"LivingRoom","SalaEstar":"LivingRoom",
    "Entry":"Entry","Ingreso":"Entry","Hall":"Entry",
    "Storage":"Storage","Bodega":"Storage","Closet":"Storage",
    "Outdoor":"Outdoor","Patio":"Outdoor","Jardin":"Outdoor","Terraza":"Outdoor",
}

def _iter_elems(root, tag):
    for el in root.iter():
        if el.tag.endswith(tag):
            yield el

def _read_svg(path: Path) -> ET.ElementTree:
    return ET.parse(str(path))

def _write_svg(tree: ET.ElementTree, path: Path):
    tree.write(str(path), encoding="utf-8", xml_declaration=True)

def _bbox_from_points(points_str: str):
    pts = []
    for token in points_str.strip().split():
        if "," in token:
            x, y = token.split(",")
            pts.append((float(x), float(y)))
    if not pts:
        return None
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)

def _viewbox_or_bbox(root):
    vb = root.getroot().attrib.get("viewBox")
    if vb:
        x,y,w,h = [float(v) for v in vb.split()]
        return x, y, x+w, y+h
    # fallback: buscar el polígono más grande
    best = None
    for poly in _iter_elems(root.getroot(), "polygon"):
        bb = _bbox_from_points(poly.attrib.get("points",""))
        if bb:
            area = (bb[2]-bb[0])*(bb[3]-bb[1])
            if best is None or area > best[0]:
                best = (area, bb)
    if best:
        return best[1]
    return (0.0,0.0,1024.0,1024.0)

def _find_floor_group(root):
    # intenta localizar el grupo del piso
    for g in _iter_elems(root, "g"):
        cls = g.attrib.get("class","")
        gid = g.attrib.get("id","")
        if "Floor" in cls or gid.startswith("Floor"):
            return g
    return None

def _collect_spaces(root):
    """Devuelve lista de clases normalizadas a partir de <g class='Space ...'>."""
    classes = []
    for g in _iter_elems(root.getroot(), "g"):
        cls = g.attrib.get("class","")
        if "Space" in cls:
            # tokens de clase, ejemplo: "Space Bedroom" o "Space Storage"
            tokens = re.split(r"\s+", cls)
            tokens = [t for t in tokens if t and t not in ("Space","Model","Floor","Floorplan")]
            if tokens:
                raw = tokens[0]
                norm = ROOM_NAME_MAP.get(raw, raw)
                classes.append(norm)
    return classes

def build_minimal_json_from_svg(model_out_svg: Path) -> dict:
    tree = _read_svg(model_out_svg)
    classes = _collect_spaces(tree)
    resumen = {}
    for c in classes:
        resumen[c] = resumen.get(c, 0) + 1
    payload = {
        "archivo": "model_out.svg",
        "Pisos": [{
            "Piso": 1,
            "resumen": resumen,
            "clases_normalizadas": resumen
        }]
    }
    return payload

def make_terreno_svg_from_model(model_svg: Path, out_path: Path):
    """Crea un 'terreno.svg' simple: mantiene bbox/viewBox y elimina grupos 'Space' (deja contorno/base)."""
    tree = _read_svg(model_svg)
    root = tree.getroot()
    # elimina grupos Space (habitaciones), deja muros/outlines
    to_remove = []
    for g in _iter_elems(tree.getroot(), "g"):
        cls = g.attrib.get("class","")
        if "Space" in cls:
            to_remove.append(g)
    for g in to_remove:
        parent = _find_parent(root, g)
        if parent is not None:
            parent.remove(g)
    _write_svg(tree, out_path)

def _find_parent(root, child):
    stack = [root]
    while stack:
        node = stack.pop()
        for c in list(node):
            if c is child:
                return node
            stack.append(c)
    return None

def ensure_terreno_and_json(sample_dir: Path) -> bool:
    sample_dir = Path(sample_dir)
    model_svg = sample_dir / "model_out.svg"  # base para inferir info
    if not model_svg.exists():
        # si sólo hay model.svg, úsalo
        alt = sample_dir / "model.svg"
        if not alt.exists():
            # no hay nada que hacer
            return False
        model_svg = alt

    terreno = sample_dir / "terreno.svg"
    if not terreno.exists():
        try:
            make_terreno_svg_from_model(model_svg, terreno)
        except Exception as e:
            print(f"[prepare] No se pudo crear terreno.svg en {sample_dir.name}: {e}")

    mjson = sample_dir / "model.json"
    if not mjson.exists():
        try:
            payload = build_minimal_json_from_svg(model_svg)
            mjson.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print(f"[prepare] No se pudo crear model.json en {sample_dir.name}: {e}")

    return True
