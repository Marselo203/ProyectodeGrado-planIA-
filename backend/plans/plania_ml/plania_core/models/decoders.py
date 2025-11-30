# plania_core/models/decoders.py
from __future__ import annotations
from typing import Dict, List, Tuple
import torch
import torch.nn as nn
import torch.nn.functional as F
class DoubleConv(nn.Module):
    def __init__(self, in_ch: int, out_ch: int, dropout: float = 0.0):
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv2d(in_ch, out_ch, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_ch, out_ch, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )
        self.drop = nn.Dropout2d(dropout) if dropout > 0 else nn.Identity()

    def forward(self, x):
        x = self.conv(x)
        x = self.drop(x)
        return x

class Up(nn.Module):
    def __init__(self, in_ch: int, skip_ch: int, out_ch: int, dropout: float = 0.0):
        super().__init__()
        self.up = nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False)
        self.conv = DoubleConv(in_ch + skip_ch, out_ch, dropout=dropout)

    def forward(self, x, skip):
        x = self.up(x)
        # Ajusta por si hay desfase (paridades)
        if x.shape[-1] != skip.shape[-1] or x.shape[-2] != skip.shape[-2]:
            x = F.interpolate(x, size=skip.shape[-2:], mode="bilinear", align_corners=False)
        x = torch.cat([x, skip], dim=1)
        return self.conv(x)

class FiLM(nn.Module):
    """
    Modulación FiLM: y = gamma * x + beta, donde gamma/beta vienen del embedding condicional.
    """
    def __init__(self, feat_ch: int, cond_dim: int):
        super().__init__()
        self.to_gamma = nn.Linear(cond_dim, feat_ch)
        self.to_beta  = nn.Linear(cond_dim, feat_ch)

    def forward(self, x: torch.Tensor, cond: torch.Tensor) -> torch.Tensor:
        """
        x:    [B, C, H, W]
        cond: [B, E]
        """
        gamma = self.to_gamma(cond).unsqueeze(-1).unsqueeze(-1)  # [B,C,1,1]
        beta  = self.to_beta(cond).unsqueeze(-1).unsqueeze(-1)   # [B,C,1,1]
        return x * (1.0 + gamma) + beta

# -------------------------
# Decoder U-Net con FiLM
# -------------------------

class UNetDecoderFiLM(nn.Module):
    """
    Recibe features de encoder {'c1','c2','c3','c4'} y un embedding condicional (req_emb).
    Devuelve logits de segmentación y heatmaps.
    """
    def __init__(
        self,
        feat_c: Tuple[int,int,int,int] = (64, 128, 256, 512),  # canales de c1..c4
        out_seg_classes: int = 2,
        out_heatmaps: int = 1,
        cond_dim: int = 128,
        base_ch: int = 256,
        dropout: float = 0.15,
    ):
        super().__init__()
        c1, c2, c3, c4 = feat_c

        # Bottleneck
        self.bottleneck = DoubleConv(c4, base_ch, dropout=dropout)

        # FiLM por nivel de decoder
        self.film4 = FiLM(base_ch, cond_dim)
        self.up3 = Up(base_ch, c3, base_ch//2, dropout=dropout)     # nivel con skip c3
        self.film3 = FiLM(base_ch//2, cond_dim)

        self.up2 = Up(base_ch//2, c2, base_ch//4, dropout=dropout)  # skip c2
        self.film2 = FiLM(base_ch//4, cond_dim)

        self.up1 = Up(base_ch//4, c1, base_ch//8, dropout=dropout)  # skip c1
        self.film1 = FiLM(base_ch//8, cond_dim)

        # Heads
        self.head_seg = nn.Conv2d(base_ch//8, out_seg_classes, kernel_size=1)
        self.head_hm  = nn.Conv2d(base_ch//8, out_heatmaps, kernel_size=1)

    def forward(self, feats: Dict[str, torch.Tensor], req_emb: torch.Tensor) -> Dict[str, torch.Tensor]:
        c1, c2, c3, c4 = feats["c1"], feats["c2"], feats["c3"], feats["c4"]

        x = self.bottleneck(c4)
        x = self.film4(x, req_emb)

        x = self.up3(x, c3)
        x = self.film3(x, req_emb)

        x = self.up2(x, c2)
        x = self.film2(x, req_emb)

        x = self.up1(x, c1)
        x = self.film1(x, req_emb)

        seg_logits = self.head_seg(x)
        heatmaps   = torch.sigmoid(self.head_hm(x))
        return {"seg_logits": seg_logits, "heatmaps": heatmaps, "feat": x} 
