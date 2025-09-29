# plans/ml/tf_seg.py
import os
import cv2
import numpy as np
import tensorflow as tf
from typing import Dict, Any, Tuple
from .categories import CLASSES, IDX_TO_NAME, INTEREST_IDXS, CLASS_COLORS

DEFAULT_MODEL_DIR = os.environ.get("SEG_MODEL_DIR", "models/segmodel")

class SegModel:
    def __init__(self, model_dir: str = DEFAULT_MODEL_DIR):
        self.model_dir = model_dir
        self.available = False
        self.infer = None
        self.target_size = None
        sm_pb = os.path.join(self.model_dir, "saved_model.pb")
        if not tf.io.gfile.exists(sm_pb):
            return  # no hay modelo

        # 1) Intentar KERAS (Keras 2/3)
        try:
            self.model = tf.keras.models.load_model(self.model_dir)
            self.available = True
            # inferir tamaño si es estático
            try:
                ishape = self.model.inputs[0].shape  # (None,H,W,3)
                H, W = int(ishape[1]), int(ishape[2])
                if H > 0 and W > 0:
                    self.target_size = (W, H)
            except Exception:
                pass
            return
        except Exception:
            pass

        # 2) Intentar SavedModel “clásico” con tag 'serve'
        try:
            self.model = tf.saved_model.load(self.model_dir, tags=['serve'])
            self.infer = self.model.signatures.get("serving_default", None)
            self.available = True

            # Detectar tamaño de entrada si es estático
            try:
                if self.infer is not None:
                    input_spec = list(self.infer.structured_input_signature[1].values())[0]
                    shp = tuple(int(x) if x is not None else -1 for x in input_spec.shape)
                    if shp[1] > 0 and shp[2] > 0:
                        self.target_size = (shp[2], shp[1])  # (W,H)
            except Exception:
                pass
        except Exception:
            # no compatible
            self.available = False

    def _prepare(self, bgr: np.ndarray):
        H, W = bgr.shape[:2]
        if self.target_size:
            resized = cv2.resize(bgr, self.target_size, interpolation=cv2.INTER_LINEAR)
        else:
            resized = bgr
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        x = rgb.astype(np.float32) / 255.0
        x = np.expand_dims(x, axis=0)  # (1,H,W,3)
        return x, (W, H)

    def _to_logits(self, outputs):
        # outputs puede ser Tensor, dict o list; devolvemos Tensor (1,H,W,K)
        if isinstance(outputs, dict):
            return list(outputs.values())[0]
        return outputs

    def predict(self, bgr: np.ndarray) -> np.ndarray:
        if not self.available:
            # sin modelo: todo background
            return np.zeros(bgr.shape[:2], dtype=np.uint8)

        x, (origW, origH) = self._prepare(bgr)

        if self.infer is not None:           # SavedModel con firma
            outputs: Dict[str, Any] = self.infer(tf.constant(x))
            logits = self._to_logits(outputs)
        else:                                 # Keras model
            logits = self.model(tf.constant(x), training=False)

        pred = tf.argmax(logits, axis=-1)[0].numpy().astype(np.uint8)
        if pred.shape[:2] != (origH, origW):
            pred = cv2.resize(pred, (origW, origH), interpolation=cv2.INTER_NEAREST)
        return pred


def colorize_overlay(bgr: np.ndarray, pred: np.ndarray) -> np.ndarray:
    out = bgr.copy()
    for cls_idx in INTEREST_IDXS:
        mask = (pred == cls_idx).astype(np.uint8) * 255
        if mask.sum() == 0:
            continue
        color = CLASS_COLORS[IDX_TO_NAME[cls_idx]]
        colored = np.zeros_like(out); colored[:] = color
        out = np.where(mask[...,None]>0, (0.4*colored + 0.6*out).astype(np.uint8), out)
    return out


def masks_by_class(pred: np.ndarray):
    res = {}
    for cls_idx in INTEREST_IDXS:
        m = (pred == cls_idx).astype(np.uint8) * 255
        if m.sum() > 0:
            res[IDX_TO_NAME[cls_idx]] = m
    return res
