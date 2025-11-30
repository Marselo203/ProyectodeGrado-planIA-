# plania_core/models/encoders.py
from __future__ import annotations
from typing import Dict, List
import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision import models

class ImageEncoderResNet34(nn.Module):
    """
    Devuelve features a 4 escalas: c1(64), c2(128), c3(256), c4(512)
    """
    def __init__(self, in_ch: int = 3):
        super().__init__()
        m = models.resnet34(weights=None)
        if in_ch != 3:
            w = m.conv1.weight
            m.conv1 = nn.Conv2d(in_ch, 64, kernel_size=7, stride=2, padding=3, bias=False)
            nn.init.kaiming_normal_(m.conv1.weight, nonlinearity="relu")
        self.stem = nn.Sequential(m.conv1, m.bn1, m.relu)      # /2
        self.pool = m.maxpool                                   # /4
        self.l1 = m.layer1                                      # /4   -> 64
        self.l2 = m.layer2                                      # /8   -> 128
        self.l3 = m.layer3                                      # /16  -> 256
        self.l4 = m.layer4                                      # /32  -> 512

    def forward(self, x: torch.Tensor) -> Dict[str, torch.Tensor]:
        x = self.stem(x)
        x = self.pool(x)
        c1 = self.l1(x)           # 64
        c2 = self.l2(c1)          # 128
        c3 = self.l3(c2)          # 256
        c4 = self.l4(c3)          # 512
        return {"c1": c1, "c2": c2, "c3": c3, "c4": c4}

class ReqEncoder(nn.Module):
    """
    MLP que convierte el vector de requisitos (conteos por clase) en un embedding.
    Ese embedding alimenta capas FiLM del decoder.
    """
    def __init__(self, in_dim: int, hidden: int = 128, out_dim: int = 128, dropout: float = 0.1):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(in_dim, hidden),
            nn.ReLU(inplace=True),
            nn.Dropout(dropout),
            nn.Linear(hidden, out_dim),
            nn.ReLU(inplace=True),
        )

    def forward(self, req_vec: torch.Tensor) -> torch.Tensor:
        """
        req_vec: [B, R]
        return:  [B, E]
        """
        return self.net(req_vec)
