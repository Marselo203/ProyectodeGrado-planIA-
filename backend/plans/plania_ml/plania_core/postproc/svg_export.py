# plania_core/postproc/svg_export.py
from __future__ import annotations
from pathlib import Path
import xml.etree.ElementTree as ET

def _svg_root(W, H):
    root = ET.Element("svg", attrib={
        "xmlns":"http://www.w3.org/2000/svg",
        "version":"1.1",
        "width": str(W),
        "height": str(H),
        "viewBox": f"0 0 {W} {H}"
    })
    return ET.ElementTree(root), root

def write_plan_svg(out_path: Path, W: int, H: int, walls_px, doors_px=None, windows_px=None): 

    tree, root = _svg_root(W, H)
    g_model = ET.SubElement(root, "g", {"id":"Model","class":"Model v1-1"})
    g_floor = ET.SubElement(g_model, "g", {"class":"Floor"})
    g_wall = ET.SubElement(g_floor, "g", {"id":"Wall","class":"Wall"})
    for (x1,y1),(x2,y2) in walls_px:
        ET.SubElement(g_wall, "line", {
            "x1": f"{x1:.2f}", "y1": f"{y1:.2f}",
            "x2": f"{x2:.2f}", "y2": f"{y2:.2f}",
            "stroke": "#000000", "stroke-width": "2"
        })
    if doors_px:
        g_door = ET.SubElement(g_floor, "g", {"id":"Door","class":"Door"})
        for (x1,y1),(x2,y2) in doors_px:
            ET.SubElement(g_door, "line", {
                "x1": f"{x1:.2f}", "y1": f"{y1:.2f}",
                "x2": f"{x2:.2f}", "y2": f"{y2:.2f}",
                "stroke": "#00AAFF", "stroke-width": "2"
            })
    if windows_px:
        g_win = ET.SubElement(g_floor, "g", {"id":"Window","class":"Window"})
        for (x1,y1),(x2,y2) in windows_px:
            ET.SubElement(g_win, "line", {
                "x1": f"{x1:.2f}", "y1": f"{y1:.2f}",
                "x2": f"{x2:.2f}", "y2": f"{y2:.2f}",
                "stroke": "#00CC66", "stroke-width": "2"
            })
    tree.write(str(out_path), encoding="utf-8", xml_declaration=True)
