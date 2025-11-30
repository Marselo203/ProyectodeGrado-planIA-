# plania_core/models/losses.py (VERSIÓN FINAL)

from __future__ import annotations
from typing import Dict, Tuple, Any
import torch
import torch.nn as nn

# --- Pérdidas especializadas ---
class HeatmapWBCE(nn.Module):
    def __init__(self, pos_weight: float = 50.0):
        super().__init__()
        self.pos_weight = pos_weight
    def forward(self, pred: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
        eps = 1e-7
        p = pred.clamp(eps, 1 - eps)
        # Ponderar más los píxeles que son parte de un pico gaussiano
        pos = (target > 0.01).float()
        weight = 1.0 + (self.pos_weight - 1.0) * pos
        bce = -(target * torch.log(p) + (1 - target) * torch.log(1 - p))
        return (weight * bce).mean()

class SegmentationLoss(nn.Module):
    def __init__(self, label_smoothing: float = 0.0, ignore_index: int = -1):
        super().__init__()
        # Usamos -1 como ignore_index por si quieres añadir clases que no se penalicen
        self.ce = nn.CrossEntropyLoss(label_smoothing=label_smoothing, ignore_index=ignore_index)
    def forward(self, logits: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
        return self.ce(logits, target.long())

# --- Pérdida Compuesta Principal ---
class CompositeLoss(nn.Module):
    def __init__(self, room_seg_w: float = 1.0, icon_seg_w: float = 1.0, hm_w: float = 1.0, 
                 hm_pos_weight: float = 50.0, label_smoothing: float = 0.0):
        super().__init__()
        self.room_seg_w = room_seg_w
        self.icon_seg_w = icon_seg_w
        self.hm_w = hm_w
        
        # Instancia una pérdida para cada una de las 3 tareas
        self.room_seg_loss = SegmentationLoss(label_smoothing=label_smoothing)
        self.icon_seg_loss = SegmentationLoss(label_smoothing=label_smoothing, ignore_index=0) # Ignora la clase 0 (Background) para los iconos
        self.hm_loss = HeatmapWBCE(pos_weight=hm_pos_weight)

    def forward(self, outputs: Dict[str, torch.Tensor], batch: Dict[str, torch.Tensor]) -> Tuple[torch.Tensor, Dict[str, Any]]:
        dev = next((t.device for t in outputs.values() if torch.is_tensor(t)), torch.device("cpu"))
        loss_total = torch.zeros((), device=dev)
        logs: Dict[str, Any] = {"loss_room_seg": 0.0, "loss_icon_seg": 0.0, "loss_hm": 0.0}
        
        # --- 1. Pérdida de Segmentación de Habitaciones ---
        if self.room_seg_w > 0 and "room_seg_logits" in outputs and "room_seg_target" in batch:
            loss = self.room_seg_loss(outputs["room_seg_logits"], batch["room_seg_target"])
            loss_total += self.room_seg_w * loss
            logs["loss_room_seg"] = loss.item()

        # --- 2. Pérdida de Segmentación de Iconos ---
        if self.icon_seg_w > 0 and "icon_seg_logits" in outputs and "icon_seg_target" in batch:
            loss = self.icon_seg_loss(outputs["icon_seg_logits"], batch["icon_seg_target"])
            loss_total += self.icon_seg_w * loss
            logs["loss_icon_seg"] = loss.item()

        # --- 3. Pérdida de Heatmaps ---
        if self.hm_w > 0 and "heatmaps" in outputs and "heatmaps" in batch:
            # Asumimos que la salida del modelo ya pasó por sigmoid
            loss = self.hm_loss(outputs["heatmaps"], batch["heatmaps"])
            loss_total += self.hm_w * loss
            logs["loss_hm"] = loss.item()
            
        if loss_total.item() == 0 and (self.room_seg_w > 0 or self.icon_seg_w > 0 or self.hm_w > 0):
            # Esta advertencia es útil si algo está mal configurado
            print("Advertencia: La pérdida total es 0. Revisa que los 'heads' en el config, los 'targets' del batch y los pesos de la pérdida estén alineados.")

        logs["loss"] = loss_total.item()
        return loss_total, logs