from xml.dom import minidom
import xml.etree.ElementTree as ET
import numpy as np, cv2, re

# ---------- helpers viewBox / escala ----------
def svg_viewbox_and_size(svg_path):
    tree = ET.parse(str(svg_path))
    root = tree.getroot()
    vb = root.attrib.get("viewBox")
    if vb:
        x, y, w, h = [float(v) for v in vb.strip().split()]
    else:
        w = float(root.attrib.get("width", 1024))
        h = float(root.attrib.get("height", 1024))
        x, y = 0.0, 0.0
    return (x, y, w, h)

def compute_scale_tx_ty(svg_path, H, W):
    vx, vy, vw, vh = svg_viewbox_and_size(svg_path)
    s = min(W / vw, H / vh)
    tx = -vx * s + (W - vw * s) * 0.5
    ty = -vy * s + (H - vh * s) * 0.5
    return s, tx, ty

def _apply(x, y, s, tx, ty):
    return float(x) * s + tx, float(y) * s + ty

# ---------- utilidades ----------
def _svg_get_size(svg_path):
    doc = minidom.parse(str(svg_path))
    svg = doc.getElementsByTagName("svg")[0]
    w = int(float(svg.getAttribute("width") or "1024"))
    h = int(float(svg.getAttribute("height") or "1024"))
    doc.unlink()
    return w, h

def _looks_like_wall(node):
    s = (node.getAttribute("id")+" "+node.getAttribute("class")).lower()
    return ("wall" in s) or ("walls" in s) or ("muro" in s)

def _parse_points_attr(pts_attr):
    pts=[]
    for pair in (pts_attr or "").split():
        if "," in pair:
            x,y = pair.split(",")
            pts.append((float(x), float(y)))
    return pts

def _parse_path_to_segments(d: str):
    """
    Parser simple para M/m, L/l, H/h, V/v, Z/z → lista de segmentos [(x1,y1),(x2,y2)].
    Ignora C/Q/A/S/T.
    """
    if not d: return []
    tokens = re.findall(r"[MmLlHhVvZz]|-?\d*\.?\d+(?:e[-+]?\d+)?", d)
    i = 0
    segs = []
    cur = (0.0, 0.0)
    start = cur
    cmd = None

    def is_cmd(t): return bool(re.fullmatch(r"[A-Za-z]", t))

    while i < len(tokens):
        t = tokens[i]; i += 1
        if is_cmd(t):
            cmd = t
        else:
            # si un número llega aquí, el cmd se mantiene (implícito)
            i -= 1

        if cmd in ("M","m"):
            # primera pareja: mover; siguientes parejas: líneas implícitas
            # abs vs rel
            # primera:
            if i + 1 >= len(tokens): break
            x = float(tokens[i]); y = float(tokens[i+1]); i += 2
            if cmd == "m": x += cur[0]; y += cur[1]
            cur = (x, y); start = cur
            # pares adicionales → L/l implícitos
            while i + 1 < len(tokens) and not is_cmd(tokens[i]):
                x = float(tokens[i]); y = float(tokens[i+1]); i += 2
                if cmd == "m": x += cur[0]; y += cur[1]
                segs.append((cur, (x, y)))
                cur = (x, y)

        elif cmd in ("L","l"):
            while i + 1 < len(tokens) and not is_cmd(tokens[i]):
                x = float(tokens[i]); y = float(tokens[i+1]); i += 2
                if cmd == "l": x += cur[0]; y += cur[1]
                segs.append((cur, (x, y)))
                cur = (x, y)

        elif cmd in ("H","h"):
            while i < len(tokens) and not is_cmd(tokens[i]):
                x = float(tokens[i]); i += 1
                if cmd == "h": x += cur[0]
                segs.append((cur, (x, cur[1])))
                cur = (x, cur[1])

        elif cmd in ("V","v"):
            while i < len(tokens) and not is_cmd(tokens[i]):
                y = float(tokens[i]); i += 1
                if cmd == "v": y += cur[1]
                segs.append((cur, (cur[0], y)))
                cur = (cur[0], y)

        elif cmd in ("Z","z"):
            segs.append((cur, start))
            cur = start

        else:
            # comandos no soportados: consumir números hasta el siguiente cmd
            while i < len(tokens) and not is_cmd(tokens[i]):
                i += 1

    return segs

# ---------- raster principal ----------
def rasterize_walls_from_svg(svg_path: str, W: int=None, H: int=None, stroke_px: int=10) -> np.ndarray:
    doc = minidom.parse(str(svg_path))
    if W is None or H is None:
        W, H = _svg_get_size(svg_path)
    s, tx, ty = compute_scale_tx_ty(svg_path, H, W)

    mask = np.zeros((H, W), dtype=np.uint8)

    def draw_seg(p1, p2):
        x1,y1 = _apply(p1[0], p1[1], s, tx, ty)
        x2,y2 = _apply(p2[0], p2[1], s, tx, ty)
        cv2.line(mask, (int(round(x1)), int(round(y1))),
                       (int(round(x2)), int(round(y2))),
                       255, thickness=stroke_px, lineType=cv2.LINE_AA)

    def walk(parent):
        for node in parent.childNodes:
            if node.nodeType != node.ELEMENT_NODE:
                continue
            tag = node.tagName.lower()

            if tag == "g":
                if _looks_like_wall(node):
                    # dibuja exclusivamente lo que parezca muro
                    for sub in node.getElementsByTagName("*"):
                        t = sub.tagName.lower()
                        if t == "line":
                            x1=float(sub.getAttribute("x1") or 0); y1=float(sub.getAttribute("y1") or 0)
                            x2=float(sub.getAttribute("x2") or 0); y2=float(sub.getAttribute("y2") or 0)
                            draw_seg((x1,y1),(x2,y2))
                        elif t == "polyline":
                            pts = _parse_points_attr(sub.getAttribute("points") or "")
                            for i in range(len(pts)-1):
                                draw_seg(pts[i], pts[i+1])
                        elif t == "polygon":
                            pts = _parse_points_attr(sub.getAttribute("points") or "")
                            if len(pts) >= 2:
                                for i in range(len(pts)):
                                    draw_seg(pts[i], pts[(i+1)%len(pts)])
                        elif t == "path":
                            segs = _parse_path_to_segments(sub.getAttribute("d") or "")
                            for a,b in segs:
                                draw_seg(a,b)
                else:
                    walk(node)

    walk(doc.documentElement)
    doc.unlink()
    return mask
