#backend/plans/views_analysis.py
import os
import uuid
import cv2
from django.conf import settings
from django.http import JsonResponse
from django.db import transaction
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser, FormParser

from .models import Project, Asset, Plan
from .ml.tf_seg import SegModel, colorize_overlay, masks_by_class
from .ml.persist import save_semantic_to_detections
from .ml.categories import CLASS_COLORS

SEG_SINGLETON = None

def get_seg_model():
    global SEG_SINGLETON
    if SEG_SINGLETON is None:
        SEG_SINGLETON = SegModel()   # carga SavedModel desde models/segmodel
    return SEG_SINGLETON

def _media_abs(rel):
    p = os.path.join(settings.MEDIA_ROOT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p

@api_view(["POST"])
@parser_classes([MultiPartParser, FormParser])
@transaction.atomic
def analyze_plan(request):
    """
    form-data:
      - image: archivo PNG/JPG
      - project_id (opcional)
      - plan_name  (opcional)
    """
    f = request.FILES.get("image")
    if not f:
        return JsonResponse({"error": "image is required"}, status=400)

    # proyecto
    project_id = request.POST.get("project_id")
    if project_id:
        project = Project.objects.get(id=project_id)
    else:
        project, _ = Project.objects.get_or_create(name="Default Project")

    plan_name = request.POST.get("plan_name") or f"Plan {uuid.uuid4().hex[:6]}"

    # guardar asset
    asset_id = uuid.uuid4()
    in_rel = f"assets/{asset_id}.png"
    in_abs = _media_abs(in_rel)
    with open(in_abs, "wb") as w:
        for chunk in f.chunks():
            w.write(chunk)

    asset = Asset.objects.create(
        id=asset_id,
        project=project,
        kind="image",
        path=in_rel
    )
    plan = Plan.objects.create(project=project, name=plan_name, base_asset=asset)

    # inferencia
    img = cv2.imread(in_abs, cv2.IMREAD_COLOR)
    seg = get_seg_model()
    pred = seg.predict(img)

    # coloreado + máscaras por clase
    overlay = colorize_overlay(img, pred)
    masks = masks_by_class(pred)

    # persistir en detections
    saved = save_semantic_to_detections(asset, plan, masks, model_name="tf-seg", model_version="2.15")

    # export overlay
    out_rel = f"results/{plan.id}.png"
    out_abs = _media_abs(out_rel)
    cv2.imwrite(out_abs, overlay)

    # conteo por clase
    counts = {k: int((m>0).any()) for k,m in masks.items()}  # al menos una instancia por clase
    # si quieres objetos por componente conectada, se puede expandir

    return JsonResponse({
        "asset_id": str(asset.id),
        "plan_id": str(plan.id),
        "result_image_url": settings.MEDIA_URL + out_rel,
        "counts": counts,
        "class_colors_bgr": CLASS_COLORS,
        "detections_saved": saved
    })
