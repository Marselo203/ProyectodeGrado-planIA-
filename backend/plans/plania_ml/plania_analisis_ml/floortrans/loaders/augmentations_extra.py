# plans/plania_ml/plania_analisis_ml/floortrans/loaders/augmentations_extra.py
"""
Augmentaciones adicionales para fine-tuning del modelo FloorTrans.
Compatibles con el pipeline de `train.py` que usa diccionarios
{'image': tensor [3,H,W], 'label': tensor [C,H,W]}.
"""
from __future__ import annotations
import random
import numpy as np
import torch
import torch.nn.functional as F


class ElasticDeformTorch:
    """
    Deformación elástica en la imagen Y en la etiqueta (modo nearest).
    Ayuda a que el modelo generalice a bordes curvados o planos distorsionados.

    Args:
        alpha  : Amplitud de desplazamiento (px)
        sigma  : Suavizado del campo de desplazamiento (px)
        p      : Probabilidad de aplicar
    """
    def __init__(self, alpha: float = 50.0, sigma: float = 10.0, p: float = 0.3):
        self.alpha = alpha
        self.sigma = sigma
        self.p = p

    def __call__(self, sample: dict) -> dict:
        if random.random() > self.p:
            return sample

        image = sample["image"]  # [3, H, W]
        label = sample["label"]  # [C, H, W]
        _, H, W = image.shape

        # Campo de desplazamiento aleatorio suavizado
        dx = self._smooth_field(H, W) * self.alpha
        dy = self._smooth_field(H, W) * self.alpha

        # Grid normalizado [-1, 1]
        grid_x, grid_y = torch.meshgrid(
            torch.linspace(-1, 1, W), torch.linspace(-1, 1, H), indexing="xy"
        )
        dx_norm = dx / (W / 2)
        dy_norm = dy / (H / 2)
        grid = torch.stack([grid_x + dx_norm, grid_y + dy_norm], dim=-1).unsqueeze(0)  # [1, H, W, 2]

        image_def = F.grid_sample(
            image.unsqueeze(0).float(), grid,
            mode="bilinear", padding_mode="reflection", align_corners=True
        ).squeeze(0)

        label_def = F.grid_sample(
            label.unsqueeze(0).float(), grid,
            mode="nearest", padding_mode="zeros", align_corners=True
        ).squeeze(0)

        sample["image"] = image_def
        sample["label"] = label_def
        return sample

    def _smooth_field(self, H, W) -> torch.Tensor:
        """Crea un campo de desplazamiento gaussiano suavizado."""
        noise = torch.randn(1, 1, H, W)
        kernel_size = max(3, int(self.sigma * 3) | 1)  # impar
        blurred = F.avg_pool2d(
            noise, kernel_size=kernel_size,
            stride=1, padding=kernel_size // 2
        )
        blurred = blurred / (blurred.std() + 1e-6)
        return blurred[0, 0]


class GaussianNoiseTorch:
    """
    Añade ruido gaussiano a la imagen para simular artefactos de compresión
    o ruido de la cámara. Solo afecta a la imagen, no a las etiquetas.

    Args:
        sigma : Desviación estándar del ruido (0-1)
        p     : Probabilidad de aplicar
    """
    def __init__(self, sigma: float = 0.03, p: float = 0.4):
        self.sigma = sigma
        self.p = p

    def __call__(self, sample: dict) -> dict:
        if random.random() > self.p:
            return sample
        image = sample["image"].float()
        noise = torch.randn_like(image) * self.sigma
        sample["image"] = (image + noise).clamp(0.0, 1.0)
        return sample


class RandomSharpenTorch:
    """
    Aplica un filtro de nitidez aleatoria a la imagen.
    Compensa imágenes borrosas generadas por OpenAI.

    Args:
        factor_range : Rango (min, max) del factor de nitidez
        p            : Probabilidad de aplicar
    """
    def __init__(self, factor_range: tuple = (0.3, 0.7), p: float = 0.3):
        self.factor_range = factor_range
        self.p = p

    def __call__(self, sample: dict) -> dict:
        if random.random() > self.p:
            return sample
        image = sample["image"].float()
        factor = random.uniform(*self.factor_range)

        # Kernel de sharpening con desenfoque gaussiano 3x3
        blur_k = torch.tensor([
            [1, 2, 1],
            [2, 4, 2],
            [1, 2, 1],
        ], dtype=torch.float32) / 16.0
        blur_k = blur_k.view(1, 1, 3, 3).expand(3, 1, 3, 3)

        blurred = F.conv2d(
            image.unsqueeze(0), blur_k,
            padding=1, groups=3
        ).squeeze(0)

        # Unsharp mask: original + factor * (original - blurred)
        sharpened = image + factor * (image - blurred)
        sample["image"] = sharpened.clamp(0.0, 1.0)
        return sample
