# plania_core/training/trainer.py
from __future__ import annotations
from typing import Dict, Any, Optional
import os, math
import torch
import torch.nn.functional as F
from torch.amp import GradScaler, autocast
from torch.utils.data import DataLoader
from tqdm import tqdm

# Importa tus métricas actualizadas (necesitarás crear esta función)
from plania_core.training.metrics import multiclass_iou

# El resto de tus imports pueden permanecer igual si no se usan aquí
# from plania_core.training.metrics_topo import match_points
# from plania_core.utils.heatmap import nms_peaks

def is_main_process() -> bool:
    # Versión simplificada para un solo proceso o el proceso principal en DDP
    if torch.distributed.is_initialized():
        return torch.distributed.get_rank() == 0
    return True

def save_ckpt(model, optimizer, epoch, path: str):
    if not is_main_process(): return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Guarda el modelo desempaquetado si estás usando DDP
    model_state = model.module.state_dict() if hasattr(model, 'module') else model.state_dict()
    torch.save({
        "model": model_state,
        "optimizer": optimizer.state_dict(),
        "epoch": epoch,
    }, path)

class EarlyStopper:
    # ... (sin cambios)
    def __init__(self, patience: int = 15, min_delta: float = 0.0):
        self.patience, self.min_delta, self.best, self.count = patience, min_delta, math.inf, 0
    def step(self, value: float) -> bool:
        if value < self.best - self.min_delta:
            self.best, self.count = value, 0
            return False
        self.count += 1
        return self.count > self.patience

def train_one_epoch(model, criterion, optimizer, loader: DataLoader, device: torch.device, amp: bool = True):
    model.train()
    dev_type = "cuda" if device.type == "cuda" else "cpu"
    scaler = GradScaler(enabled=(amp and dev_type == "cuda"))

    running = {"loss": 0.0, "loss_room_seg": 0.0, "loss_icon_seg": 0.0, "loss_hm": 0.0}
    n_batches = 0
    
    pbar = tqdm(loader, desc="Train", leave=False, disable=not is_main_process())

    for batch in pbar:
        batch_dev = {k: v.to(device, non_blocking=True) for k, v in batch.items() if torch.is_tensor(v)}

        optimizer.zero_grad(set_to_none=True)

        with autocast(device_type=dev_type, enabled=amp):
            outputs = model(batch_dev['image'], batch_dev['req'])

            # --- LÓGICA DE REDIMENSIONAMIENTO ROBUSTA ---
            target_size = next((t.shape[-2:] for k, t in batch_dev.items() if k.endswith('_target')), None)
            
            outputs_resized = {}
            if target_size:
                for key, tensor in outputs.items():
                    if torch.is_tensor(tensor) and tensor.ndim == 4:
                        outputs_resized[key] = F.interpolate(tensor, size=target_size, mode='bilinear', align_corners=False)
                    else:
                        outputs_resized[key] = tensor
            else:
                outputs_resized = outputs
            # --- FIN DE LA LÓGICA ---

            loss, logs = criterion(outputs_resized, batch_dev)

        scaler.scale(loss).backward()
        scaler.step(optimizer)
        scaler.update()

        # Acumula las pérdidas por sus nombres correctos
        for key in running:
            running[key] += logs.get(key, 0.0)
        n_batches += 1
        
        if is_main_process():
            pbar.set_postfix(loss=running["loss"]/n_batches)

    # Calcula el promedio de las pérdidas
    for key in running:
        running[key] /= max(1, n_batches)
        
    return running

@torch.no_grad()
def validate_one_epoch(model, criterion, loader: DataLoader, device: torch.device, amp: bool = True):
    model.eval()
    dev_type = "cuda" if device.type == "cuda" else "cpu"

    # Métricas y pérdidas a rastrear
    running = {"loss": 0.0, "loss_room_seg": 0.0, "loss_icon_seg": 0.0, "loss_hm": 0.0, "iou_room": 0.0, "iou_icon": 0.0}
    n_batches = 0
    
    pbar = tqdm(loader, desc="Val", leave=False, disable=not is_main_process())

    for batch in pbar:
        batch_dev = {k: v.to(device, non_blocking=True) for k, v in batch.items() if torch.is_tensor(v)}

        with autocast(device_type=dev_type, enabled=amp):
            outputs = model(batch_dev['image'], batch_dev['req'])
            
            # --- LÓGICA DE REDIMENSIONAMIENTO ROBUSTA (idéntica a train) ---
            target_size = next((t.shape[-2:] for k, t in batch_dev.items() if k.endswith('_target')), None)
            outputs_resized = {}
            if target_size:
                for key, tensor in outputs.items():
                    if torch.is_tensor(tensor) and tensor.ndim == 4:
                        outputs_resized[key] = F.interpolate(tensor, size=target_size, mode='bilinear', align_corners=False)
                    else:
                        outputs_resized[key] = tensor
            else:
                outputs_resized = outputs

            loss, logs = criterion(outputs_resized, batch_dev)

        # --- CÁLCULO DE MÉTRICAS ACTUALIZADO ---
        # mIoU para segmentación de habitaciones
        if "room_seg_logits" in outputs_resized:
            iou, _ = multiclass_iou(outputs_resized["room_seg_logits"], batch_dev["room_seg_target"])
            running["iou_room"] += iou

        # mIoU para segmentación de iconos
        if "icon_seg_logits" in outputs_resized:
            iou, _ = multiclass_iou(outputs_resized["icon_seg_logits"], batch_dev["icon_seg_target"], ignore_index=0)
            running["iou_icon"] += iou
            
        for key in running:
            if key in logs: # Acumula pérdidas
                running[key] += logs[key]
        n_batches += 1

    for key in running:
        running[key] /= max(1, n_batches)
        
    return running


def fit(model, criterion, optimizer, train_loader, val_loader, device, epochs, start_epoch,
        early_stop_patience, amp, ckpt_dir, scheduler, logger):
    stopper = EarlyStopper(patience=early_stop_patience)
    best_val_loss = float("inf")
    history = {"train": [], "val": []}

    for epoch in range(1, epochs + 1):
        # ... (código set_epoch_sampler se mantiene si usas DDP) ...

        tr_logs = train_one_epoch(model, criterion, optimizer, train_loader, device, amp=amp)
        val_logs = validate_one_epoch(model, criterion, val_loader, device, amp=amp)
        
        history["train"].append(tr_logs)
        history["val"].append(val_logs)

        if is_main_process():
            # --- IMPRESIÓN DE LOGS ACTUALIZADA ---
            print(f"[{epoch:03d}] "
                  f"Train Loss: {tr_logs['loss']:.4f} "
                  f"(Room: {tr_logs['loss_room_seg']:.3f}, Icon: {tr_logs['loss_icon_seg']:.3f}, HM: {tr_logs['loss_hm']:.3f}) | "
                  f"Val Loss: {val_logs['loss']:.4f} | "
                  f"IoU Room: {val_logs['iou_room']:.3f} | IoU Icon: {val_logs['iou_icon']:.3f}")
            
            if logger:
                logger.log_epoch(epoch, tr_logs, val_logs)

            save_ckpt(model, optimizer, epoch, os.path.join(ckpt_dir, "last.pt"))
            if val_logs["loss"] < best_val_loss:
                best_val_loss = val_logs["loss"]
                save_ckpt(model, optimizer, epoch, os.path.join(ckpt_dir, "best.pt"))
                print(f"    -> New best validation loss: {best_val_loss:.4f}. Checkpoint saved.")

        if scheduler:
            scheduler.step()

        if stopper.step(val_logs["loss"]):
            if is_main_process():
                print(f"\nEarly stopping en epoch {epoch} (mejor val_loss={best_val_loss:.4f})")
            break
        
    # ... (barrier() si usas DDP) ...
    return history