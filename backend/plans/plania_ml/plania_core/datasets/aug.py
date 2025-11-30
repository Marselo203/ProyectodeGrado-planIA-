# plania_core/datasets/aug.py
from __future__ import annotations
import inspect
import cv2
import albumentations as A

def _padifneeded(image_size: int):
    """
    PadIfNeeded compatible con distintas versiones (value/border_value y mask_value).
    """
    params = set(inspect.signature(A.PadIfNeeded).parameters.keys())
    kwargs = dict(min_height=image_size, min_width=image_size, border_mode=cv2.BORDER_CONSTANT)
    if "border_value" in params:
        kwargs["border_value"] = 0
        if "mask_value" in params:
            kwargs["mask_value"] = 0
    else:
        if "value" in params:
            kwargs["value"] = 0
        if "mask_value" in params:
            kwargs["mask_value"] = 0
    return A.PadIfNeeded(**kwargs)

def _affine():
    """
    Usa Affine si existe; cae a ShiftScaleRotate si no.
    Detecta parámetros válidos de la versión instalada (evita warnings).
    """
    if hasattr(A, "Affine"):
        import inspect
        params = set(inspect.signature(A.Affine).parameters.keys())
        kwargs = dict(
            scale=(0.92, 1.08),
            rotate=(-10, 10),
            translate_percent=(-0.02, 0.02),
            interpolation=cv2.INTER_LINEAR,
            mask_interpolation=cv2.INTER_NEAREST,
            p=0.85,
        )
        if "cval" in params:
            kwargs["cval"] = 0
        if "cval_mask" in params:
            kwargs["cval_mask"] = 0
        if "fit_output" in params:
            kwargs["fit_output"] = False
        return A.Affine(**kwargs)
    else:
        # Fallback para versiones antiguas
        import inspect
        params = set(inspect.signature(A.ShiftScaleRotate).parameters.keys())
        kwargs = dict(
            shift_limit=0.02, scale_limit=0.08, rotate_limit=10,
            border_mode=cv2.BORDER_CONSTANT, p=0.85
        )
        if "value" in params:       kwargs["value"] = 0
        if "mask_value" in params:  kwargs["mask_value"] = 0
        return A.ShiftScaleRotate(**kwargs)

def build_train_aug(image_size: int) -> A.BasicTransform:
    # Solo geométricas (no brillo/ruido) para evitar tocar heatmaps
    return A.Compose([
        A.LongestMaxSize(max_size=image_size, interpolation=cv2.INTER_LINEAR),
        _padifneeded(image_size),
        _affine(),
        A.HorizontalFlip(p=0.5),
    ], additional_targets={
        "seg": "mask",        # la segmentación es máscara
        "heatmaps": "mask",   # tratamos heatmaps como máscara: reciben SOLO geométricas
    })

def build_val_aug(image_size: int) -> A.BasicTransform:
    return A.Compose([
        A.LongestMaxSize(max_size=image_size, interpolation=cv2.INTER_LINEAR),
        _padifneeded(image_size),
    ], additional_targets={
        "seg": "mask",
        "heatmaps": "mask",
    })
