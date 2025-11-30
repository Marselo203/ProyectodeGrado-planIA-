# plania_core/geometry/svg_io.py
from __future__ import annotations
from typing import Dict, List, Tuple
from xml.dom.minidom import Document

_UNIT_TO_PX = {
    "px": 1.0,
    "in": 96.0,      # SVG default
    "cm": 96.0/2.54,
    "mm": 96.0/25.4,
}

def _poly_to_points_attr(poly: List[Tuple[float, float]]) -> str:
    return " ".join([f"{float(x):.2f},{float(y):.2f}" for x, y in poly])

def _maybe_flip_y(poly: List[Tuple[float,float]], H: float, y_dir: str) -> List[Tuple[float,float]]:
    if y_dir.lower() != "up":
        return poly
    return [(x, H - y) for (x,y) in poly]

def write_plan_svg(
    representation: Dict,
    width: int,
    height: int,
    out_path: str,
    stroke_wall: str = "#222222",
    stroke_door: str = "#1f78b4",
    stroke_window: str = "#33a02c",
    stroke_width: int = 2,
    units: str = "px",         # "px" | "mm" | "cm"
    add_viewBox: bool = True,  # añade viewBox="0 0 W H"
    y_dir: str = "down"        # "down" (imagen) | "up" (cartesiano)
):
    doc = Document()
    svg = doc.createElement("svg")
    svg.setAttribute("xmlns", "http://www.w3.org/2000/svg")
    svg.setAttribute("width", f"{width}{units if units=='px' else units}")
    svg.setAttribute("height", f"{height}{units if units=='px' else units}")
    if add_viewBox:
        svg.setAttribute("viewBox", f"0 0 {width} {height}")
    doc.appendChild(svg)

    def add_group(id_):
        g = doc.createElement("g")
        g.setAttribute("id", id_)
        svg.appendChild(g)
        return g

    # helper para invertir Y si y_dir="up"
    def XY(p):
        x, y = p
        if y_dir == "up":
            return float(x), float(height - y)
        return float(x), float(y)

    g_wall = add_group("Wall")
    g_door = add_group("Door")
    g_win  = add_group("Window")
    g_fix  = add_group("FixedFurnitureSet")
    g_lbl  = add_group("Labels")

    # Walls
    for w in representation.get("walls", []):
        poly = w.get("polygon", [])
        el = doc.createElement("polygon")
        pts = " ".join([f"{XY(p)[0]:.2f},{XY(p)[1]:.2f}" for p in poly])
        el.setAttribute("points", pts)
        el.setAttribute("fill", "none")
        el.setAttribute("stroke", stroke_wall)
        el.setAttribute("stroke-width", str(stroke_width))
        g_wall.appendChild(el)

    # Doors/Windows as segments
    def add_segment(g, p1, p2, color):
        (x1,y1) = XY(p1); (x2,y2) = XY(p2)
        line = doc.createElement("line")
        line.setAttribute("x1", f"{x1:.2f}")
        line.setAttribute("y1", f"{y1:.2f}")
        line.setAttribute("x2", f"{x2:.2f}")
        line.setAttribute("y2", f"{y2:.2f}")
        line.setAttribute("stroke", color)
        line.setAttribute("stroke-width", str(stroke_width))
        g.appendChild(line)

    for d in representation.get("doors", []):
        add_segment(g_door, d["p1"], d["p2"], stroke_door)

    for w in representation.get("windows", []):
        add_segment(g_win, w["p1"], w["p2"], stroke_window)

    # Fixed furniture polygons (optional)
    for it in representation.get("icons", []):
        poly = it.get("polygon")
        if not poly: 
            continue
        el = doc.createElement("polygon")
        pts = " ".join([f"{XY(p)[0]:.2f},{XY(p)[1]:.2f}" for p in poly])
        el.setAttribute("points", pts)
        el.setAttribute("fill", "none")
        el.setAttribute("stroke", "#888888")
        el.setAttribute("stroke-width", "1")
        el.setAttribute("class", it.get("class", "FixedFurniture"))
        g_fix.appendChild(el)

    # Labels
    for lab in representation.get("labels", []):
        x, y = XY(lab['at'])
        text = doc.createElement("text")
        text.setAttribute("x", f"{x:.2f}")
        text.setAttribute("y", f"{y:.2f}")
        text.setAttribute("font-size", "10")
        text.appendChild(doc.createTextNode(lab.get("text", "")))
        g_lbl.appendChild(text)

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc.toprettyxml(indent="  "))
