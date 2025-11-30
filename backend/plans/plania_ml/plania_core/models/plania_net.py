# plania_core/models/plania_net.py
from __future__ import annotations
from typing import Dict
import torch
import torch.nn as nn

from plania_core.models.encoders import ImageEncoderResNet34, ReqEncoder
from plania_core.models.decoders import UNetDecoderFiLM

class PlaniaNet(nn.Module):
    def __init__(
        self,
        in_ch: int = 3,
        num_room_classes: int | None = None, 
        num_icon_classes: int | None = None,
        req_dim: int = 9,
        cond_dim: int = 128,
        num_seg_classes: int = 2,
        heatmap_channels: int = 1,
        dropout: float = 0.15,
        backbone: str = "resnet34",
        heads: dict | None = None,
          # <- NUEVO
    ):
        super().__init__()
        
        self.heads = heads or {"wall_mask":1, "joints":1, "doors":0, "windows":0, "room_mask":0}
        assert backbone == "resnet34"
        self.img_enc = ImageEncoderResNet34(in_ch=in_ch)
        self.req_enc = ReqEncoder(in_dim=req_dim, hidden=128, out_dim=cond_dim, dropout=dropout)
        self.dec     = UNetDecoderFiLM(
            feat_c=(64,128,256,512),
            out_seg_classes=num_seg_classes,         # mantener compat: seg_logits
            out_heatmaps=heatmap_channels,           # mantener compat: heatmaps
            cond_dim=cond_dim,
            base_ch=256,
            dropout=dropout
        )

    # Heads opcionales desde el mapa final del decoder (1x1)
        C = 256 // 8  # canal de salida del último bloque del decoder
        # Head para segmentación de habitaciones
        if self.heads.get("room_seg", 0):
            self.room_seg_head = nn.Conv2d(C, num_room_classes, kernel_size=1)
        if self.heads.get("joints", 0):
            self.joints_head = nn.Conv2d(C, heatmap_channels, kernel_size=1) 

    # Head para segmentación de iconos
        if self.heads.get("icon_seg", 0):
            self.icon_seg_head = nn.Conv2d(C, num_icon_classes, kernel_size=1)

        if self.heads.get("room_mask", 0) > 0:
            self.room_head = nn.Conv2d(C, 1, kernel_size=1)
        else:
            self.room_head = None

        if self.heads.get("doors", 0) > 0:
            self.doors_head = nn.Conv2d(C, self.heads["doors"], kernel_size=1)
        else:
            self.doors_head = None

        if self.heads.get("windows", 0) > 0:
            self.windows_head = nn.Conv2d(C, self.heads["windows"], kernel_size=1)
        else:
            self.windows_head = None
        
    # En plania_net.py
    def forward(self, image: torch.Tensor, req: torch.Tensor) -> Dict[str, torch.Tensor]:
        feats = self.img_enc(image)
        req_emb = self.req_enc(req)
    
    # --- Llama al decodificador UNA SOLA VEZ ---
        decoder_output = self.dec(feats, req_emb)
        shared_feat = decoder_output["feat"]
    
    # Empieza con las salidas originales del decodificador (si las necesitas)
        out = {
        "seg_logits": decoder_output.get("seg_logits"),
        "heatmaps": decoder_output.get("heatmaps")
            }

    # --- Aplica todas las cabezas a las características compartidas ---
        if self.heads.get("room_seg") and hasattr(self, 'room_seg_head'):
            out["room_seg_logits"] = self.room_seg_head(shared_feat)
        
        if self.heads.get("icon_seg") and hasattr(self, 'icon_seg_head'):
            out["icon_seg_logits"] = self.icon_seg_head(shared_feat)
        
        if self.heads.get("joints") and hasattr(self, 'joints_head'):
        # Sobrescribe el heatmap por defecto con el de la cabeza dedicada si existe
            out["heatmaps"] = torch.sigmoid(self.joints_head(shared_feat))
        
    # Cabezas opcionales/antiguas (si aún las necesitas)
        if self.heads.get("doors") and self.doors_head is not None:
            out["doors"] = torch.sigmoid(self.doors_head(shared_feat))
        
        if self.heads.get("windows") and self.windows_head is not None:
            out["windows"] = torch.sigmoid(self.windows_head(shared_feat))
        
        if self.heads.get("room_mask") and self.room_head is not None:
            out["room_mask"] = torch.sigmoid(self.room_head(shared_feat))
        
        return out
