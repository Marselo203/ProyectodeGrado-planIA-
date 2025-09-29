import cv2
import numpy as np
from django.db import transaction
from django.contrib.gis.geos import Polygon, LinearRing
from plans.models import Category, Detection, Asset, Plan

def ensure_categories(names):
    m = {}
    for n in names:
        cat, _ = Category.objects.get_or_create(name=n)
        m[n] = cat.id
    return m

def _largest_polygon_from_mask(mask: np.ndarray):
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    polys = []
    for cnt in contours:
        if len(cnt) < 3:
            continue
        pts = [(float(x), float(y)) for [x,y] in cnt.squeeze(1)]
        if pts[0] != pts[-1]:
            pts.append(pts[0])
        try:
            ring = LinearRing(pts)
            polys.append(Polygon(ring, srid=0))
        except Exception:
            pass
    if not polys:
        return None, None
    areas = [p.area for p in polys]
    idx = int(np.argmax(areas))
    poly = polys[idx]

    x, y, w, h = cv2.boundingRect(contours[idx])
    bbox = [float(x), float(y), float(x+w), float(y+h)]
    return poly, bbox

@transaction.atomic
def save_semantic_to_detections(asset: Asset, plan: Plan, masks_dict: dict, model_name="tf-seg", model_version="2.15"):
    catmap = ensure_categories(list(masks_dict.keys()))
    saved = 0
    for name, mask in masks_dict.items():
        geom, bbox = _largest_polygon_from_mask(mask)
        Detection.objects.create(
            asset=asset,
            plan=plan,
            model_name=model_name,
            model_version=model_version,
            score=1.0,                 # segmentación semántica (sin score por instancia)
            category_id=catmap[name],
            bbox=bbox,
            geom=geom
        )
        saved += 1
    return saved
