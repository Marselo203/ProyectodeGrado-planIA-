#svg2dxf.py
"""
Conversor robusto de planos SVG -> DXF pensado para planos arquitectónicos.

- Detecta capas según palabras clave en español/inglés (muros, puertas, ventanas, etc.).
- Soporta grupos <g> con transform="..." (translate, scale, rotate, matrix).
- Convierte line, rect, circle, polyline, polygon, path, text a entidades DXF editables.
- Uso:
    python svg_floorplan_to_dxf.py
    (luego escribir el nombre del archivo SVG en la consola, que debe estar en la carpeta actual)
o:
    python svg_floorplan_to_dxf.py plano.svg
"""

import os
import sys
import math
import re
import xml.etree.ElementTree as ET

import ezdxf
from svgpathtools import parse_path


# ======================= UTILIDADES DE TRANSFORMACIÓN =======================

def parse_transform_attr(transform_str):
    """
    Parsea el atributo SVG transform y devuelve una matriz (a, b, c, d, e, f)
    siguiendo la convención SVG: [a c e; b d f; 0 0 1].
    Soporta: matrix, translate, scale, rotate (sobre el origen).
    """
    if not transform_str:
        return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

    transform_str = transform_str.strip()
    cmd_re = re.compile(r'(matrix|translate|scale|rotate)\s*\(([^)]*)\)')
    current = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

    for name, params in cmd_re.findall(transform_str):
        nums = []
        for p in params.replace(',', ' ').split():
            try:
                nums.append(float(p))
            except ValueError:
                pass

        if name == "matrix" and len(nums) >= 6:
            m = (nums[0], nums[1], nums[2], nums[3], nums[4], nums[5])
        elif name == "translate":
            tx = nums[0] if len(nums) >= 1 else 0.0
            ty = nums[1] if len(nums) >= 2 else 0.0
            m = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif name == "scale":
            sx = nums[0] if len(nums) >= 1 else 1.0
            sy = nums[1] if len(nums) >= 2 else sx
            m = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == "rotate":
            angle_deg = nums[0] if nums else 0.0
            angle = math.radians(angle_deg)
            cos_a = math.cos(angle)
            sin_a = math.sin(angle)
            # Rotación respecto al origen (no considera cx, cy para simplificar)
            m = (cos_a, sin_a, -sin_a, cos_a, 0.0, 0.0)
        else:
            continue

        current = matrix_multiply(current, m)

    return current


def matrix_multiply(m1, m2):
    """
    Multiplica dos matrices SVG (a, b, c, d, e, f).
    Resultado = m1 ∘ m2 (aplica primero m2, luego m1).
    """
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    a = a1 * a2 + c1 * b2
    b = b1 * a2 + d1 * b2
    c = a1 * c2 + c1 * d2
    d = b1 * c2 + d1 * d2
    e = a1 * e2 + c1 * f2 + e1
    f = b1 * e2 + d1 * f2 + f1
    return (a, b, c, d, e, f)


def apply_matrix_to_point(m, x, y):
    """Aplica la matriz SVG a un punto (x, y)."""
    a, b, c, d, e, f = m
    x_new = a * x + c * y + e
    y_new = b * x + d * y + f
    return x_new, y_new


# ======================= UTILIDADES GENERALES =======================

def get_tag(elem):
    """Quita el namespace de un tag: {http://www.w3.org/2000/svg}rect -> rect."""
    return elem.tag.split('}')[-1]


def parse_length(value, default=0.0):
    """Convierte longitud SVG (ej: '100', '100px', '100mm') a float (sin unidades)."""
    if value is None:
        return default
    value = value.strip()
    if not value:
        return default
    for suf in ("px", "mm", "cm", "pt", "m", "in"):
        if value.endswith(suf):
            value = value[:-len(suf)]
            break
    try:
        return float(value)
    except ValueError:
        return default


def parse_points(points_attr):
    """
    Parsea el atributo 'points' de polyline/polygon.
    Admite formatos: 'x1,y1 x2,y2', 'x1 y1 x2 y2', etc.
    Devuelve lista de (x, y).
    """
    if not points_attr:
        return []

    txt = points_attr.replace(',', ' ')
    parts = [p for p in txt.split() if p]
    coords = []
    i = 0
    while i + 1 < len(parts):
        try:
            x = float(parts[i])
            y = float(parts[i + 1])
            coords.append((x, y))
        except ValueError:
            pass
        i += 2
    return coords


# ======================= CLASIFICACIÓN ARQUITECTÓNICA =======================

ARCH_LAYER_KEYWORDS = {
    "MUROS": [
        "muro", "muros", "wall", "walls", "tabique", "tabiques",
        "partition", "particion", "partición"
    ],
    "PUERTAS": [
        "door", "doors", "puerta", "puertas", "porton", "portón",
        "puerta principal", "doorway"
    ],
    "VENTANAS": [
        "window", "windows", "ventana", "ventanas", "vent", "abrir",
        "hueco ventana"
    ],
    "COLUMNAS": [
        "columna", "columnas", "column", "pillar", "pilar", "pilares",
        "struct", "structural"
    ],
    "ESCALERAS": [
        "escalera", "escaleras", "stairs", "stair", "step", "steps",
        "rampa", "ramp"
    ],
    "COTAS": [
        "cota", "cotas", "dimension", "dimensions", "dim", "acota",
        "acotado"
    ],
    "EJES": [
        "eje", "ejes", "axis", "axes", "grid", "grilla", "reticula",
        "retícula"
    ],
    "MOBILIARIO": [
        "mobiliario", "furniture", "mesa", "table", "chair", "silla",
        "cama", "bed", "sofa", "sofá", "armario", "closet", "wardrobe",
        "desk", "escritorio"
    ],
    "SANITARIOS": [
        "sanitario", "sanitarios", "baño", "banos", "bath", "toilet",
        "wc", "lavabo", "lavamanos", "ducha", "shower", "tina", "bathtub"
    ],
    "TEXTOS": [
        "texto", "label", "etiqueta", "room", "ambiente", "nombre",
        "area", "área", "sup", "superficie"
    ],
}


def classify_arch_layer(elem, inherited_layer=None):
    """
    Intenta adivinar una capa arquitectónica según:
    - class, id, inkscape:label, data-layer, data-name
    - texto interno (para <text>)
    - capa heredada de grupos padres
    """
    texts = []

    # Atributos típicos
    for attr in ("class", "id", "data-layer", "data-name", "label"):
        v = elem.get(attr)
        if v:
            texts.append(v)

    # Atributo específico de Inkscape y otros namespaces
    for ns_attr in elem.attrib:
        if ns_attr.endswith("label"):
            texts.append(elem.attrib[ns_attr])

    # Texto interno si es un <text>
    if get_tag(elem) == "text":
        txt = "".join(elem.itertext()).strip()
        if txt:
            texts.append(txt)

    # Heredado
    if inherited_layer:
        texts.append(inherited_layer)

    hay_texto = " ".join(texts).lower()

    # Buscar por palabras clave
    for layer_name, keywords in ARCH_LAYER_KEYWORDS.items():
        for kw in keywords:
            if kw in hay_texto:
                return layer_name

    # Heurísticas por tipo de elemento si no encontramos nada
    tag = get_tag(elem)
    if tag == "text":
        return inherited_layer or "TEXTOS"
    if tag == "circle" and not inherited_layer:
        return "COLUMNAS"  # muchos planos usan círculos para columnas
    if tag in ("line", "polyline", "polygon", "path", "rect") and not inherited_layer:
        return "MUROS"  # preferimos muros como default geométrico

    return inherited_layer or "OTROS"


# ======================= CONVERSOR PRINCIPAL =======================

def svg_floorplan_to_dxf(svg_file, dxf_file, scale=1.0, flip_y=True, path_sample_base=64):
    # ---------- Leer SVG ----------
    tree = ET.parse(svg_file)
    root = tree.getroot()

    # Dimensiones y viewBox
    svg_width = parse_length(root.get("width"), default=0.0)
    svg_height = parse_length(root.get("height"), default=0.0)
    viewbox = root.get("viewBox")
    vb_min_x = vb_min_y = 0.0
    if viewbox:
        parts = [p for p in viewbox.replace(',', ' ').split() if p]
        if len(parts) == 4:
            try:
                vb_min_x, vb_min_y, vb_w, vb_h = [float(x) for x in parts]
                if svg_width <= 0:
                    svg_width = vb_w
                if svg_height <= 0:
                    svg_height = vb_h
            except ValueError:
                pass

    if svg_height <= 0:
        svg_height = 1000.0  # fallback razonable para planos

    # ---------- Crear DXF ----------
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()

    layer_counts = {}

    def ensure_layer(name):
        if not name:
            name = "OTROS"
        if name not in doc.layers:
            doc.layers.add(name=name)
        return name

    def register_entity(layer_name):
        layer_counts[layer_name] = layer_counts.get(layer_name, 0) + 1

    def svg_to_dxf_point(x, y, transform_matrix):
        # Aplica transformaciones SVG, viewBox, escala y flip de Y
        x_t, y_t = apply_matrix_to_point(transform_matrix, x, y)
        # Ajuste por viewBox
        x_t -= vb_min_x
        y_t -= vb_min_y
        # Escala y flip
        x_d = x_t * scale
        if flip_y:
            y_d = (svg_height - y_t) * scale
        else:
            y_d = y_t * scale
        return x_d, y_d

    def handle_element(elem, current_matrix, inherited_layer):
        tag = get_tag(elem)

        # Actualizar transform local
        own_transform = parse_transform_attr(elem.get("transform"))
        transform_matrix = matrix_multiply(current_matrix, own_transform)

        # Clasificar capa
        layer_name = classify_arch_layer(elem, inherited_layer)
        layer_name = ensure_layer(layer_name)

        # --- Geometría según el tipo ---
        if tag == "line":
            x1 = parse_length(elem.get("x1"))
            y1 = parse_length(elem.get("y1"))
            x2 = parse_length(elem.get("x2"))
            y2 = parse_length(elem.get("y2"))
            p1 = svg_to_dxf_point(x1, y1, transform_matrix)
            p2 = svg_to_dxf_point(x2, y2, transform_matrix)
            msp.add_line(p1, p2, dxfattribs={"layer": layer_name})
            register_entity(layer_name)

        elif tag == "rect":
            x = parse_length(elem.get("x"))
            y = parse_length(elem.get("y"))
            w = parse_length(elem.get("width"))
            h = parse_length(elem.get("height"))

            # Esquinas del rectángulo en SVG
            p1 = (x, y)
            p2 = (x + w, y)
            p3 = (x + w, y + h)
            p4 = (x, y + h)
            pts = [
                svg_to_dxf_point(*p1, transform_matrix),
                svg_to_dxf_point(*p2, transform_matrix),
                svg_to_dxf_point(*p3, transform_matrix),
                svg_to_dxf_point(*p4, transform_matrix),
            ]
            msp.add_lwpolyline(pts, dxfattribs={"layer": layer_name}, format="xy", close=True)
            register_entity(layer_name)

        elif tag == "circle":
            cx = parse_length(elem.get("cx"))
            cy = parse_length(elem.get("cy"))
            r = parse_length(elem.get("r"))
            # El radio también debe pasar por transformación (simplificado: escala uniforme)
            center = svg_to_dxf_point(cx, cy, transform_matrix)
            # Aproximamos radio usando un punto desplazado en X
            px, py = svg_to_dxf_point(cx + r, cy, transform_matrix)
            radius = math.dist(center, (px, py))
            msp.add_circle(center, radius, dxfattribs={"layer": layer_name})
            register_entity(layer_name)

        elif tag in ("polyline", "polygon"):
            pts_svg = parse_points(elem.get("points", ""))
            if pts_svg:
                pts_dxf = [svg_to_dxf_point(x, y, transform_matrix) for x, y in pts_svg]
                close = (tag == "polygon")
                msp.add_lwpolyline(pts_dxf, dxfattribs={"layer": layer_name}, format="xy", close=close)
                register_entity(layer_name)

        elif tag == "path":
            d = elem.get("d")
            if d:
                try:
                    path = parse_path(d)
                except Exception:
                    path = None

                if path:
                    length = path.length(error=1e-2)
                    # Más largo → más puntos, mínimo 32
                    num_samples = max(32, int(path_sample_base * (length / 200.0)))
                    points = []
                    for i in range(num_samples + 1):
                        t = i / num_samples
                        point = path.point(t)
                        x, y = float(point.real), float(point.imag)
                        points.append(svg_to_dxf_point(x, y, transform_matrix))
                    msp.add_lwpolyline(points, dxfattribs={"layer": layer_name}, format="xy", close=False)
                    register_entity(layer_name)

        elif tag == "text":
            x = parse_length(elem.get("x"))
            y = parse_length(elem.get("y"))
            pos = svg_to_dxf_point(x, y, transform_matrix)
            text_value = "".join(elem.itertext()).strip()
            if text_value:
                text_entity = msp.add_text(
                    text_value,
                    dxfattribs={
                        "layer": layer_name,
                        "height": 2.5 * scale,
                    },
                )

        # Posicionamiento robusto según la versión de ezdxf
                if hasattr(text_entity, "set_placement"):
            # ezdxf moderno
                    text_entity.set_placement(pos)
                elif hasattr(text_entity, "set_pos"):
            # por si tu versión sí tiene set_pos
                    text_entity.set_pos(pos)
                else:
            # fallback compatible: asignar el punto de inserción directamente
                    text_entity.dxf.insert = pos

                register_entity(layer_name)


        # Procesar hijos, heredando la capa detectada y la transformación acumulada
        for child in elem:
            handle_element(child, transform_matrix, layer_name)

    # Comenzar desde la raíz
    identity_matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    handle_element(root, identity_matrix, inherited_layer=None)

    # Guardar DXF
    doc.saveas(dxf_file)

    # Resumen
    print(f"\nDXF generado: {dxf_file}")
    print("Resumen de entidades por capa:")
    for layer, count in sorted(layer_counts.items(), key=lambda x: x[0]):
        print(f"  - {layer}: {count} entidad(es)")


def main():
    if len(sys.argv) >= 2:
        svg_name = sys.argv[1]
    else:
        print("=== Conversor SVG -> DXF para planos arquitectónicos ===")
        svg_name = input("Nombre del archivo SVG (en la carpeta actual): ").strip()

    if not svg_name.lower().endswith(".svg"):
        svg_name += ".svg"

    svg_path = os.path.abspath(svg_name)
    if not os.path.isfile(svg_path):
        print(f"ERROR: No se encontró el archivo '{svg_path}'.")
        sys.exit(1)

    dxf_name = os.path.splitext(svg_path)[0] + ".dxf"
    print(f"Convirtiendo '{svg_path}' -> '{dxf_name}' ...")

    # Escala típica: muchos SVG están en px asumiendo 1px ~ 1 unidad.
    # Para planos reales quizá quieras 1 unidad DXF = 1 mm, 1 cm o 1 m.
    scale = 1.0

    svg_floorplan_to_dxf(svg_path, dxf_name, scale=scale, flip_y=True, path_sample_base=96)


if __name__ == "__main__":
    main()
