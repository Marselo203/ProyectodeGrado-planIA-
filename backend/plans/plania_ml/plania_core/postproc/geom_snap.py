# plania_core/postproc/geom_snap.py
from __future__ import annotations
from shapely.geometry import LineString, Point
import numpy as np

def snap_segment_to_nearest_wall(seg, wall_segments, tol=4.0):
    """
    seg: ((x1,y1),(x2,y2)) en pixeles
    wall_segments: lista de segmentos ((x1,y1),(x2,y2)) en pixeles
    """
    if not wall_segments: return seg
    ls = LineString(seg)
    walls = [LineString(w) for w in wall_segments]
    # punto más cercano de cada endpoint a paredes
    p1 = Point(seg[0]); p2 = Point(seg[1])
    best1 = min(walls, key=lambda w: w.distance(p1))
    best2 = min(walls, key=lambda w: w.distance(p2))
    q1 = np.array(best1.interpolate(best1.project(p1)).coords[0])
    q2 = np.array(best2.interpolate(best2.project(p2)).coords[0])
    # si está dentro de tolerancia, sustituimos
    e1 = p1.distance(best1); e2 = p2.distance(best2)
    a = tuple(q1) if e1 <= tol else seg[0]
    b = tuple(q2) if e2 <= tol else seg[1]
    return (a, b)
