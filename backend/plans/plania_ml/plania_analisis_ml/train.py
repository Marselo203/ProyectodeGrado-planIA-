#plans/plania_ml/plania_analisis_ml/train.py
import matplotlib
matplotlib.use('pdf')
import sys
import os
from torch.cuda import amp
import logging
import json
import argparse
import torch
import torch.nn as nn
import torch.nn.functional as F
import numpy as np
import pandas as pd
from datetime import datetime
from plans.plania_ml.plania_analisis_ml.floortrans.loaders.augmentations import (RandomCropToSizeTorch,
                                              ResizePaddedTorch,
                                              Compose,
                                              DictToTensor,
                                              ColorJitterTorch,
                                              RandomRotations)
from torchvision.transforms import RandomChoice
from torch.utils import data
from torch.nn.functional import softmax
from tqdm import tqdm

from plans.plania_ml.plania_analisis_ml.floortrans.loaders import FloorplanSVG
from plans.plania_ml.plania_analisis_ml.floortrans.models import get_model
from plans.plania_ml.plania_analisis_ml.floortrans.losses import UncertaintyLoss
from plans.plania_ml.plania_analisis_ml.floortrans.metrics import get_px_acc, runningScore
from tensorboardX import SummaryWriter
from torch.optim.lr_scheduler import ReduceLROnPlateau
import matplotlib.pyplot as plt
import torch
from torch import nn
import pathlib

# TF32 API nueva (PyTorch 2.9+)
torch.backends.cuda.matmul.fp32_precision = 'tf32'
torch.backends.cudnn.conv.fp32_precision = 'tf32'
torch.set_float32_matmul_precision('high')

def save_checkpoint(path, epoch, model, criterion, optimizer, scheduler, scaler, best_metrics: dict):
    state = {
        'epoch': epoch,
        'model_state': model.state_dict(),
        'criterion_state': criterion.state_dict() if hasattr(criterion, 'state_dict') else None,
        'optimizer_state': optimizer.state_dict(),
        'scheduler_state': scheduler.state_dict() if scheduler is not None else None,
        'scaler_state': scaler.state_dict() if scaler is not None else None,
        'best_metrics': best_metrics,
    }
    torch.save(state, path)

def load_checkpoint(path, model, criterion, optimizer, scheduler, scaler, map_location='cuda'):
    if not os.path.exists(path):
        return 0, {}  # Si no existe, empezar desde 0
    
    ckpt = torch.load(path, map_location=map_location)
    model.load_state_dict(ckpt['model_state'])
    if ckpt.get('criterion_state') and hasattr(criterion, 'load_state_dict'):
        criterion.load_state_dict(ckpt['criterion_state'])
    if optimizer is not None and ckpt.get('optimizer_state'):
        optimizer.load_state_dict(ckpt['optimizer_state'])
    if scheduler is not None and ckpt.get('scheduler_state'):
        scheduler.load_state_dict(ckpt['scheduler_state'])
    if scaler is not None and ckpt.get('scaler_state'):
        scaler.load_state_dict(ckpt['scaler_state'])
    start_epoch = int(ckpt.get('epoch', 0))
    best_metrics = ckpt.get('best_metrics', {})
    return start_epoch, best_metrics

def train(args, log_dir, writer, logger):
    with open(log_dir+'/args.json', 'w') as out:
        json.dump(vars(args), out, indent=4)

    # Augmentation setup
    if args.scale:
        aug = Compose([RandomChoice([RandomCropToSizeTorch(data_format='dict', size=(args.image_size, args.image_size)),
                                     ResizePaddedTorch((0, 0), data_format='dict', size=(args.image_size, args.image_size))]),
                       RandomRotations(format='cubi'),
                       DictToTensor(),
                       ColorJitterTorch()])
    else:
        aug = Compose([RandomCropToSizeTorch(data_format='dict', size=(args.image_size, args.image_size)),
                       RandomRotations(format='cubi'),
                       DictToTensor(),
                       ColorJitterTorch()])

    # Setup Dataloader
    writer.add_text('parameters', str(vars(args)))
    logging.info('Loading data...')
    train_set = FloorplanSVG(args.data_path, 'train.txt', format='lmdb', augmentations=aug)
    val_set = FloorplanSVG(args.data_path, 'val.txt', format='lmdb', augmentations=DictToTensor())

    num_workers = 0 if args.debug else args.workers

    trainloader = data.DataLoader(
        train_set, 
        batch_size=args.batch_size, 
        shuffle=True,
        num_workers=num_workers, 
        pin_memory=True, 
        persistent_workers=(num_workers > 0),
        prefetch_factor=2 if num_workers > 0 else None,
        drop_last=True
    )
    valloader = data.DataLoader(
        val_set, 
        batch_size=1, 
        shuffle=False,
        num_workers=num_workers, 
        pin_memory=True, 
        persistent_workers=(num_workers > 0),
        prefetch_factor=2 if num_workers > 0 else None
    )

    # Setup Model
    logging.info('Loading model...')
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    input_slice = [21, 12, 11]

    if args.arch == 'hg_furukawa_original':
        model = get_model(args.arch, 51)
        criterion = UncertaintyLoss(input_slice=input_slice)

        if args.furukawa_weights:
            logger.info(f"Loading furukawa weights from: {args.furukawa_weights}")
            ckpt = torch.load(args.furukawa_weights, map_location=device)
            model.load_state_dict(ckpt['model_state'], strict=True)
            if 'criterion_state' in ckpt and ckpt['criterion_state'] is not None:
                try:
                    criterion.load_state_dict(ckpt['criterion_state'])
                except Exception as e:
                    logger.warning(f"No se pudo cargar criterion_state: {e}")
        model.conv4_   = nn.Conv2d(256, args.n_classes, kernel_size=1, bias=True)
        model.upsample = nn.ConvTranspose2d(args.n_classes, args.n_classes, kernel_size=4, stride=4)

        for m in [model.conv4_, model.upsample]:
            if hasattr(m, "weight") and m.weight is not None:
                nn.init.kaiming_normal_(m.weight, mode='fan_out', nonlinearity='relu')
            if hasattr(m, "bias") and m.bias is not None:
                nn.init.constant_(m.bias, 0)
    else:
        model = get_model(args.arch, args.n_classes)
        criterion = UncertaintyLoss(input_slice=input_slice)

    model = model.to(device)
    if args.channels_last:
        model = model.to(memory_format=torch.channels_last)

    scaler = torch.amp.GradScaler('cuda', enabled=args.amp)

    if not args.debug:
        try:
            dummy = torch.zeros((2, 3, args.image_size, args.image_size), device=device)
            model(dummy)
            writer.add_graph(model, dummy)
            del dummy
            torch.cuda.empty_cache()
        except Exception as e:
            logger.warning(f"No se añadió grafo a TensorBoard: {e}")

    params = [{'params': model.parameters(), 'lr': args.l_rate},
              {'params': criterion.parameters(), 'lr': args.l_rate}]
    
    if args.optimizer == 'adam-patience':
        optimizer = torch.optim.Adam(params, eps=1e-8, betas=(0.9, 0.999))
        scheduler = ReduceLROnPlateau(optimizer, 'min', patience=args.patience, factor=0.5)
    elif args.optimizer == 'adam-patience-previous-best':
        optimizer = torch.optim.Adam(params, eps=1e-8, betas=(0.9, 0.999))
        scheduler = None
    elif args.optimizer == 'sgd':
        def lr_drop(epoch):
            return (1 - epoch/args.n_epoch)**0.9
        optimizer = torch.optim.SGD(params, momentum=0.9, weight_decay=10**-4, nesterov=True)
        scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda=lr_drop)
    elif args.optimizer == 'adam-scheduler':
        def lr_drop(epoch):
            return 0.5 ** np.floor(epoch / args.l_rate_drop)
        optimizer = torch.optim.Adam(params, eps=1e-8, betas=(0.9, 0.999))
        scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda=lr_drop)
    else:
        optimizer = torch.optim.Adam(params, eps=1e-8, betas=(0.9, 0.999))
        scheduler = None

    best_metrics = {'best_loss': float('inf'),
                    'best_loss_var': float('inf'),
                    'best_train_loss': float('inf'),
                    'best_acc': 0.0}
    start_epoch = 0
    loaded_best = None

    # CORRECCIÓN: Usar args.ckpt_dir en lugar de log_dir para checkpoints
    if args.resume is not None:
        resume_path = os.path.join(args.ckpt_dir, args.resume) if not os.path.isabs(args.resume) else args.resume
        if os.path.exists(resume_path):
            logger.info(f"Resuming from checkpoint: {resume_path}")
            start_epoch, loaded_best = load_checkpoint(
                resume_path, model, criterion, optimizer, scheduler, scaler, map_location=device
            )
            logger.info(f"Resumed at epoch={start_epoch}")
        else:
            logger.warning(f"Checkpoint not found: {resume_path}")

    if loaded_best:
        best_metrics.update(loaded_best)
        logger.info(f"best_metrics: {best_metrics}")
    
    logger.info(f"Starting at epoch={start_epoch}, best_metrics={best_metrics}")
    
    running_metrics_room_val = runningScore(input_slice[1])
    running_metrics_icon_val = runningScore(input_slice[2])
    no_improvement = 0
    first_best = True

    if args.weights is not None:
        weights_path = os.path.join(args.ckpt_dir, args.weights) if not os.path.isabs(args.weights) else args.weights
        if os.path.exists(weights_path):
            logger.info("Loading model and optimizer from checkpoint '{}'".format(weights_path))
            checkpoint = torch.load(weights_path)
            model.load_state_dict(checkpoint['model_state'])
            if 'criterion_state' in checkpoint:
                criterion.load_state_dict(checkpoint['criterion_state'])
            if not args.new_hyperparams and 'optimizer_state' in checkpoint:
                optimizer.load_state_dict(checkpoint['optimizer_state'])
                logger.info("Using old optimizer state.")
            logger.info("Loaded checkpoint '{}' (epoch {})".format(weights_path, checkpoint.get('epoch', 'unknown')))
        else:
            logger.info("No checkpoint found at '{}'".format(weights_path)) 

    total_train_batches = len(trainloader)
    total_val_batches = len(valloader)
    
    for epoch in range(start_epoch, args.n_epoch):
        model.train()
        losses_epoch = []
        
        loss_accumulator = {}
        var_accumulator = {}
        s_accumulator = {}
        count_accumulator = 0

        optimizer.zero_grad(set_to_none=True)

        train_pbar = tqdm(trainloader, total=total_train_batches, ncols=80, leave=False)
        for i, samples in enumerate(train_pbar):
            images = samples['image'].to(device, non_blocking=True)
            if args.channels_last:
                images = images.to(memory_format=torch.channels_last)
            labels = samples['label'].to(device, non_blocking=True)

            with torch.amp.autocast('cuda', enabled=args.amp):
                outputs = model(images)
                loss = criterion(outputs, labels) / args.accum_steps

            scaler.scale(loss).backward()

            if (i + 1) % args.accum_steps == 0:
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)

            losses_epoch.append(loss.item() * args.accum_steps)
            
            loss_dict = criterion.get_loss()
            var_dict = criterion.get_var() 
            s_dict = criterion.get_s()
            
            for k, v in loss_dict.items():
                val = v.item() if hasattr(v, 'item') else float(v)
                if k not in loss_accumulator:
                    loss_accumulator[k] = 0.0
                loss_accumulator[k] += val
                
            for k, v in var_dict.items():
                val = v.item() if hasattr(v, 'item') else float(v)
                if k not in var_accumulator:
                    var_accumulator[k] = 0.0
                var_accumulator[k] += val
                
            for k, v in s_dict.items():
                val = v.item() if hasattr(v, 'item') else float(v)
                if k not in s_accumulator:
                    s_accumulator[k] = 0.0
                s_accumulator[k] += val
                
            count_accumulator += 1
            
            if i % 10 == 0:
                train_pbar.set_description(f"Epoch {epoch+1} Loss: {loss.item() * args.accum_steps:.4f}")

        avg_loss = float(np.mean(losses_epoch))
        loss_mean = {k: v / count_accumulator for k, v in loss_accumulator.items()}
        variance_mean = {k: v / count_accumulator for k, v in var_accumulator.items()}
        s_mean = {k: v / count_accumulator for k, v in s_accumulator.items()}

        logging.info("Epoch [%d/%d] Loss: %.4f" % (epoch+1, args.n_epoch, avg_loss))

        writer.add_scalars('training/loss', loss_mean, global_step=1+epoch)
        writer.add_scalars('training/variance', variance_mean, global_step=1+epoch)
        writer.add_scalars('training/s', s_mean, global_step=1+epoch)
        
        current_lr = {'base': optimizer.param_groups[0]['lr']}
        if len(optimizer.param_groups) > 1:
            current_lr['var'] = optimizer.param_groups[1]['lr']
        writer.add_scalars('training/lr', current_lr, global_step=1+epoch)

        # Validation
        model.eval()
        val_loss_accumulator = {}
        val_var_accumulator = {}
        val_s_accumulator = {}
        val_count_accumulator = 0
        
        running_metrics_room_val.reset()
        running_metrics_icon_val.reset()
        px_rooms = 0
        px_icons = 0
        total_px = 0

        with torch.no_grad():
            val_pbar = tqdm(valloader, total=total_val_batches, ncols=80, leave=False)
            for i_val, samples_val in enumerate(val_pbar):
                images_val = samples_val['image'].to(device, non_blocking=True)
                if args.channels_last:
                    images_val = images_val.to(memory_format=torch.channels_last)
                labels_val = samples_val['label'].to(device, non_blocking=True)

                with torch.amp.autocast('cuda', enabled=args.amp):
                    outputs = model(images_val)
                    labels_val = F.interpolate(labels_val, size=outputs.shape[2:], mode='bilinear', align_corners=False)
                    loss = criterion(outputs, labels_val)

                room_pred = outputs[0, input_slice[0]:input_slice[0]+input_slice[1]].argmax(0)
                room_gt = labels_val[0, input_slice[0]]
                running_metrics_room_val.update(room_gt.cpu().numpy(), room_pred.cpu().numpy())

                icon_pred = outputs[0, input_slice[0]+input_slice[1]:].argmax(0)
                icon_gt = labels_val[0, input_slice[0]+1]
                running_metrics_icon_val.update(icon_gt.cpu().numpy(), icon_pred.cpu().numpy())

                total_px += outputs[0, 0].numel()
                pr, pi = get_px_acc(outputs[0], labels_val[0], input_slice, 0)
                px_rooms += float(pr)
                px_icons += float(pi)

                loss_dict = criterion.get_loss()
                var_dict = criterion.get_var()
                s_dict = criterion.get_s()
                
                for k, v in loss_dict.items():
                    val = v.item() if hasattr(v, 'item') else float(v)
                    if k not in val_loss_accumulator:
                        val_loss_accumulator[k] = 0.0
                    val_loss_accumulator[k] += val
                    
                for k, v in var_dict.items():
                    val = v.item() if hasattr(v, 'item') else float(v)
                    if k not in val_var_accumulator:
                        val_var_accumulator[k] = 0.0
                    val_var_accumulator[k] += val
                    
                for k, v in s_dict.items():
                    val = v.item() if hasattr(v, 'item') else float(v)
                    if k not in val_s_accumulator:
                        val_s_accumulator[k] = 0.0
                    val_s_accumulator[k] += val
                    
                val_count_accumulator += 1

        val_loss = {k: v / val_count_accumulator for k, v in val_loss_accumulator.items()}
        val_variance = {k: v / val_count_accumulator for k, v in val_var_accumulator.items()}
        val_s = {k: v / val_count_accumulator for k, v in val_s_accumulator.items()}

        room_score, room_class_iou = running_metrics_room_val.get_scores()
        icon_score, icon_class_iou = running_metrics_icon_val.get_scores()
        px_acc = room_score["Mean Acc"] + icon_score["Mean Acc"]

        logging.info("val_loss: "+str(val_loss))
        writer.add_scalars('validation loss', val_loss, global_step=1+epoch)
        writer.add_scalars('validation variance', val_variance, global_step=1+epoch)
        
        # CORRECCIÓN: Lógica de reducción de LR corregida
        if args.optimizer == 'adam-patience':
            if scheduler is not None:
                scheduler.step(val_loss['total loss with variance'])
        elif args.optimizer == 'adam-patience-previous-best':
            current_loss_var = float(val_loss['total loss with variance'])
            best_loss_var = best_metrics.get('best_loss_var', float('inf'))
            
            if current_loss_var < best_loss_var:
                best_metrics['best_loss_var'] = current_loss_var
                no_improvement = 0
                logger.info(f"New best loss with variance: {current_loss_var:.4f}")
            else:
                no_improvement += 1
                logger.info(f"No improvement for {no_improvement} epochs. Best: {best_loss_var:.4f}, Current: {current_loss_var:.4f}")
            
            if no_improvement >= args.patience:
                # CORRECCIÓN: Usar la ruta correcta del checkpoint
                best_model_path = os.path.join(args.ckpt_dir, 'model_best_val_loss_var.pth')
                if os.path.exists(best_model_path):
                    logger.info(f"No improvement for {no_improvement} epochs. Loading best model and reducing LR.")
                    checkpoint = torch.load(best_model_path)
                    model.load_state_dict(checkpoint['model_state'])
                    
                    # Reducir learning rate
                    for param_group in optimizer.param_groups:
                        param_group['lr'] *= 0.1
                    logger.info(f"Reduced learning rate to {optimizer.param_groups[0]['lr']}")
                    
                    no_improvement = 0
                else:
                    logger.warning(f"Best model not found at {best_model_path}. Skipping LR reduction.")
        elif args.optimizer in ('sgd', 'adam-scheduler'):
            if scheduler is not None:
                scheduler.step(epoch+1)

        # Actualizar mejores métricas
        best_metrics['best_loss'] = min(best_metrics['best_loss'], float(val_loss['total loss']))
        best_metrics['best_loss_var'] = min(best_metrics['best_loss_var'], float(val_loss['total loss with variance']))
        best_metrics['best_train_loss'] = min(best_metrics['best_train_loss'], float(avg_loss))
        best_metrics['best_acc'] = max(best_metrics['best_acc'], float(px_acc))

        # CORRECCIÓN: Todas las rutas de guardado usan args.ckpt_dir y extensión .pth
        best_main_path = os.path.join(args.ckpt_dir, 'model_best_val_loss_var.pth')
        if float(val_loss['total loss with variance']) <= best_metrics['best_loss_var']:
            logger.info("New BEST (val loss w/ var). Saving checkpoint...")
            save_checkpoint(best_main_path, epoch+1, model, criterion, optimizer,
                    scheduler if 'scheduler' in locals() else None, scaler, best_metrics)

        if (epoch + 1) % args.save_every == 0:
            epoch_path = os.path.join(args.ckpt_dir, f'epoch_{epoch+1:04d}.pth')
            save_checkpoint(epoch_path, epoch+1, model, criterion, optimizer,
                    scheduler if 'scheduler' in locals() else None, scaler, best_metrics)

        last_path = os.path.join(args.ckpt_dir, 'last.pth')
        save_checkpoint(last_path, epoch+1, model, criterion, optimizer,
                scheduler if 'scheduler' in locals() else None, scaler, best_metrics)

        # Logging adicional
        writer.add_scalars('validation/room/general', room_score, global_step=1+epoch)
        writer.add_scalars('validation/room/IoU', room_class_iou['Class IoU'], global_step=1+epoch)
        writer.add_scalars('validation/room/Acc', room_class_iou['Class Acc'], global_step=1+epoch)

        writer.add_scalars('validation/icon/general', icon_score, global_step=1+epoch)
        writer.add_scalars('validation/icon/IoU', icon_class_iou['Class IoU'], global_step=1+epoch)
        writer.add_scalars('validation/icon/Acc', icon_class_iou['Class Acc'], global_step=1+epoch)

        writer.add_scalars('validation/loss', val_loss, global_step=1+epoch)
        writer.add_scalars('validation/variance', val_variance, global_step=1+epoch)
        writer.add_scalars('validation/s', val_s, global_step=1+epoch)

        # CORRECCIÓN: Guardar modelos adicionales en args.ckpt_dir (no en log_dir)
        if float(val_loss['total loss with variance']) <= best_metrics['best_loss_var']:
            # Guardar también en formato simple para compatibilidad
            simple_state = {
                'epoch': epoch+1,
                'model_state': model.state_dict(),
                'criterion_state': criterion.state_dict(),
                'optimizer_state': optimizer.state_dict(),
                'best_loss': best_metrics['best_loss_var']
            }
            torch.save(simple_state, os.path.join(args.ckpt_dir, "model_best_simple.pth"))

        torch.cuda.empty_cache()

    logger.info("Training completed. Saving final model...")
    final_path = os.path.join(args.ckpt_dir, 'model_final.pth')
    save_checkpoint(final_path, args.n_epoch, model, criterion, optimizer,
            scheduler if 'scheduler' in locals() else None, scaler, best_metrics)

if __name__ == '__main__':
    time_stamp = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")
    parser = argparse.ArgumentParser(description='Hyperparameters')
    parser.add_argument('--arch', nargs='?', type=str, default='hg_furukawa_original',
                        help='Architecture to use.')
    parser.add_argument('--optimizer', nargs='?', type=str, default='adam-patience-previous-best',
                        help='Optimizer to use [\'adam, sgd\']')
    parser.add_argument('--data-path', nargs='?', type=str, default='data/cubicasa5k/',
                        help='Path to data directory')
    parser.add_argument('--n-classes', nargs='?', type=int, default=44,
                        help='# of the epochs')
    parser.add_argument('--n-epoch', nargs='?', type=int, default=1000,
                        help='# of the epochs')
    parser.add_argument('--batch-size', nargs='?', type=int, default=26,
                        help='Batch Size')
    parser.add_argument('--image-size', nargs='?', type=int, default=256,
                        help='Image size in training')
    parser.add_argument('--l-rate', nargs='?', type=float, default=1e-3,
                        help='Learning Rate')
    parser.add_argument('--l-rate-var', nargs='?', type=float, default=1e-3,
                        help='Learning Rate for Variance')
    parser.add_argument('--l-rate-drop', nargs='?', type=float, default=200,
                        help='Learning rate drop after how many epochs?')
    parser.add_argument('--patience', nargs='?', type=int, default=10,
                        help='Learning rate drop patience')
    parser.add_argument('--feature-scale', nargs='?', type=int, default=1,
                        help='Divider for # of features to use')
    parser.add_argument('--weights', nargs='?', type=str, default=None,
                        help='Path to previously trained model weights file .pkl')
    parser.add_argument('--furukawa-weights', nargs='?', type=str, default=None,
                        help='Path to previously trained furukawa model weights file .pkl')
    parser.add_argument('--new-hyperparams', nargs='?', type=bool,
                        default=False, const=True,
                        help='Continue training with new hyperparameters')
    parser.add_argument('--log-path', nargs='?', type=str, default='runs_cubi/',
                        help='Path to log directory')
    parser.add_argument('--debug', nargs='?', type=bool,
                        default=False, const=True,
                        help='Continue training with new hyperparameters')
    parser.add_argument('--plot-samples', nargs='?', type=bool,
                        default=False, const=True,
                        help='Plot floorplan segmentations to Tensorboard.')
    parser.add_argument('--scale', nargs='?', type=bool,
                        default=False, const=True,
                        help='Rescale to 256x256 augmentation.')
    parser.add_argument('--resume', type=str, default=None, help='Ruta a checkpoint .pth para reanudar')
    parser.add_argument('--ckpt-dir', type=str, default='checkpoints', help='Carpeta para checkpoints')
    parser.add_argument('--save-every', type=int, default=1, help='Guardar cada N épocas')
    parser.add_argument('--amp', action='store_true', help='Usar mixed precision (FP16) con GradScaler')
    parser.add_argument('--channels-last', action='store_true', help='Usar memory_format channels_last')
    parser.add_argument('--accum-steps', type=int, default=1, help='Acumulación de gradiente (OOM helper)')
    parser.add_argument('--workers', type=int, default=4, help='num_workers DataLoader (i5-8400 ~4)')
    args = parser.parse_args()

    log_dir = str(pathlib.Path(args.log_path) / time_stamp)
    pathlib.Path(log_dir).mkdir(parents=True, exist_ok=True)
    pathlib.Path(args.ckpt_dir).mkdir(parents=True, exist_ok=True)
    writer = SummaryWriter(log_dir)
    logger = logging.getLogger('train')
    logger.setLevel(logging.DEBUG)
    fh = logging.FileHandler(log_dir+'/train.log')
    fh.setLevel(logging.DEBUG)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    fh.setFormatter(formatter)
    logger.addHandler(fh)
    
    train(args, log_dir, writer, logger)