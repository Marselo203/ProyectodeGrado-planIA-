# En plania_core/training/metrics.py

import torch
import numpy as np

@torch.no_grad()
def multiclass_iou(pred_logits: torch.Tensor, target: torch.Tensor, ignore_index: int = -1):
    """
    Calcula el Mean Intersection over Union (mIoU) para segmentación multiclase.
    
    Args:
        pred_logits (torch.Tensor): Salida del modelo (B, C, H, W).
        target (torch.Tensor): Máscara de etiquetas (B, H, W).
        ignore_index (int): Índice de clase a ignorar en el cálculo.
        
    Returns:
        tuple: (mIoU promedio del batch, iou por clase)
    """
    # Obtener las clases predichas
    pred = torch.argmax(pred_logits, dim=1) # (B, H, W)
    
    # Mover a CPU para cálculo con NumPy
    pred_np = pred.cpu().numpy()
    target_np = target.cpu().numpy()
    
    num_classes = pred_logits.shape[1]
    
    batch_iou = []
    
    for i in range(pred_np.shape[0]): # Iterar sobre cada imagen en el batch
        p = pred_np[i].flatten()
        t = target_np[i].flatten()
        
        # Ignorar píxeles con la clase 'ignore_index'
        mask = t != ignore_index
        p = p[mask]
        t = t[mask]

        # Matriz de confusión para esta imagen
        conf_matrix = np.bincount(
            num_classes * t + p,
            minlength=num_classes**2
        ).reshape(num_classes, num_classes)
        
        intersection = np.diag(conf_matrix)
        union = conf_matrix.sum(axis=1) + conf_matrix.sum(axis=0) - intersection
        
        # Evitar división por cero para clases no presentes en la imagen
        iou_per_class = intersection / (union + 1e-6)
        
        # Calcular mIoU solo para clases presentes en el target
        present_classes = np.unique(t)
        if len(present_classes) > 0:
            mean_iou = np.mean(iou_per_class[present_classes])
            batch_iou.append(mean_iou)

    avg_iou = np.mean(batch_iou) if batch_iou else 0.0
    
    # También puedes devolver el IoU por clase si quieres un análisis más detallado,
    # pero para el logging principal, el promedio es suficiente.
    return avg_iou, None # Devolvemos None para iou_per_class por simplicidad