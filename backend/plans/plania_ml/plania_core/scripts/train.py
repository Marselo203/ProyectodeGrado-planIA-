# plania_core/scripts/train.py
from __future__ import annotations
import os, argparse, time, csv
from datetime import datetime, timedelta
from ruamel.yaml import YAML

import torch
import torch.backends.cudnn as cudnn
from torch.utils.data import DataLoader
from torch.utils.data.distributed import DistributedSampler
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR, StepLR
from torch.nn.parallel import DistributedDataParallel as DDP

from plania_core.utils.seed import set_seed
from plania_core.datasets.svgjson_dataset import SvgJsonFloorDataset,CLASS_ORDER
from plania_core.models.plania_net import PlaniaNet
from plania_core.models.losses import CompositeLoss
from plania_core.training.trainer import fit, is_main_process

# ----------------- Logging -----------------
class CSV_TB_Logger:
    def __init__(self, logdir: str, run: str, enable_tb: bool = True):
        self.dir = os.path.join(logdir, run)
        os.makedirs(self.dir, exist_ok=True)
        
        # --- CAMPOS ACTUALIZADOS CON TIMESTAMP ---
        fields = ["epoch", "timestamp", "loss", "loss_room_seg", "loss_icon_seg", "loss_hm", "val_loss", "val_iou_room", "val_iou_icon"]
        
        self.csv_file = open(os.path.join(self.dir, "metrics.csv"), "w", newline="", encoding="utf-8")
        self.writer = csv.DictWriter(self.csv_file, fieldnames=fields)
        self.writer.writeheader()
        
        self.tb = None
        if enable_tb:
            try:
                from torch.utils.tensorboard import SummaryWriter
                self.tb = SummaryWriter(log_dir=os.path.join(self.dir, "tb"))
            except Exception: self.tb = None

    @staticmethod
    def _fmt(v):
        try: return f"{float(v):.6f}"
        except: return str(v)

    def log_epoch(self, epoch: int, tr: dict, va: dict):
        row = {
            "epoch": epoch,
            "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'), # <-- AÑADIDO
            "loss": tr.get("loss"), "loss_room_seg": tr.get("loss_room_seg"),
            "loss_icon_seg": tr.get("loss_icon_seg"), "loss_hm": tr.get("loss_hm"),
            "val_loss": va.get("loss"), "val_iou_room": va.get("iou_room"),
            "val_iou_icon": va.get("iou_icon"),
        }
        self.writer.writerow({k: self._fmt(v) for k, v in row.items()})
        self.csv_file.flush()
        
        if self.tb:
             self.tb.add_scalars("Loss/train", {k.replace('loss_', ''): v for k, v in tr.items() if "loss" in k}, epoch)
             self.tb.add_scalars("Loss/val", {k.replace('loss_', ''): v for k, v in va.items() if "loss" in k}, epoch)
             self.tb.add_scalars("IoU/val", {k.replace('iou_', ''): v for k, v in va.items() if "iou" in k}, epoch)
             self.tb.flush()

# ----------------- Utils -----------------
def _expand_env_in_dict(d):
    def exp(v):
        if isinstance(v, str):
            return os.path.expandvars(v)
        return v
    if isinstance(d, dict):
        return {k: exp(v) for k, v in d.items()}
    return d

def load_cfg(path: str):
    yaml = YAML(typ="safe")
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.load(f)
    if "data" in cfg:   cfg["data"]   = _expand_env_in_dict(cfg["data"])
    if "train" in cfg:  cfg["train"]  = _expand_env_in_dict(cfg["train"])
    if "model" in cfg:  cfg["model"]  = _expand_env_in_dict(cfg["model"])
    if "optim" in cfg:  cfg["optim"]  = _expand_env_in_dict(cfg["optim"])
    if "eval" in cfg:   cfg["eval"]   = _expand_env_in_dict(cfg["eval"])
    return cfg

def is_win(): return os.name == "nt"

def manual_setup_distributed(backend: str,
                             rank: int,
                             world_size: int,
                             master_addr: str | None,
                             master_port: int | None,
                             use_file_store: bool,
                             file_store_path: str | None,
                             timeout_sec: int = 1200):
    """
    Inicializa DDP sin torchrun, usando:
      - TCPStore ('tcp://addr:port')  ó
      - FileStore ('file://path_compartido')
    """
    assert world_size >= 1, "world_size debe ser >= 1"
    if world_size == 1:
        return 0, 1, 0  # rank, world, local_rank

    if use_file_store:
        assert file_store_path, "--file-store-path requerido con --use-file-store"
        init_method = f"file://{file_store_path}"
    else:
        assert master_addr and master_port, "--master-addr y --master-port son requeridos (TCP)"
        init_method = f"tcp://{master_addr}:{master_port}"

    # Evitar problemas libuv con algunos wheels en Windows
    os.environ.setdefault("USE_LIBUV", "0")

    torch.distributed.init_process_group(
        backend=backend,
        init_method=init_method,
        rank=rank,
        world_size=world_size,
        timeout=timedelta(seconds=timeout_sec),
    )
    local_rank = 0  # un proceso por máquina
    return rank, world_size, local_rank

def build_dataloaders(cfg, distributed: bool):
    data_cfg = cfg.get("data", {})
    model_cfg = cfg.get("model", {})
    
    base_args = {
        "H": data_cfg["H"], "W": data_cfg["W"], "require_gt": True, 
        "heads": model_cfg.get("heads", {}).keys()
    }
    extra_args = {k: v for k, v in data_cfg.items() if k not in base_args and k not in ['train_split', 'val_split', 'test_split', 'root']}

    train_ds = SvgJsonFloorDataset(root=data_cfg["train_split"], **base_args, **extra_args)
    val_ds = SvgJsonFloorDataset(root=data_cfg["val_split"], **base_args, **extra_args)


    if len(train_ds) == 0: raise RuntimeError(f"Split de entrenamiento vacío.")
    if len(val_ds) == 0: raise RuntimeError(f"Split de validación vacío.")
    
    # ... (el resto de la función para crear DataLoaders se mantiene igual) ...
    train_sampler = DistributedSampler(train_ds, shuffle=True) if distributed else None
    val_sampler   = DistributedSampler(val_ds,   shuffle=False) if distributed else None

    tr_workers = int(cfg["train"].get("num_workers", 4))
    va_workers = int(cfg.get("eval", {}).get("num_workers", tr_workers))

    train_dl = DataLoader(
        train_ds,
        batch_size=int(cfg["train"]["batch_size"]),
        shuffle=(train_sampler is None),
        sampler=train_sampler,
        num_workers=tr_workers,
        pin_memory=True,
        persistent_workers=(tr_workers > 0),
        drop_last=True
    )
    val_dl = DataLoader(
        val_ds,
        batch_size=max(1, int(cfg["train"]["batch_size"]) // 2),
        shuffle=False,
        sampler=val_sampler,
        num_workers=va_workers,
        pin_memory=True,
        persistent_workers=(va_workers > 0),
        drop_last=False
    )

    req_dim_hint = len(data_cfg.get("CLASS_ORDER", CLASS_ORDER))
    return train_dl, val_dl, req_dim_hint

def main():
    torch.backends.cuda.matmul.allow_tf32 = True
    cudnn.benchmark = True

    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, type=str, help="Ruta al archivo de configuración YAML.")
    ap.add_argument("--resume", type=str, default=None, help="Ruta a un checkpoint (.pt) para reanudar el entrenamiento,")
    ap.add_argument("--epochs", type=int, default=None)
    ap.add_argument("--lr", type=float, default=None)
    ap.add_argument("--out", type=str, default="ckpt")
    ap.add_argument("--logdir", type=str, default="logs")
    ap.add_argument("--run", type=str, default=None)

    # Distribuido manual (sin torchrun)
    ap.add_argument("--dist-backend", type=str, default=None, help="nccl|gloo (Windows usa gloo)")
    ap.add_argument("--rank", type=int, default=0, help="rank de este proceso")
    ap.add_argument("--world-size", type=int, default=1, help="N total de procesos (nodos)")
    ap.add_argument("--master-addr", type=str, default=None, help="IP/host del Node-0 (TCP)")
    ap.add_argument("--master-port", type=int, default=29500, help="Puerto del Node-0 (TCP)")
    ap.add_argument("--use-file-store", action="store_true", help="Usar FileStore en lugar de TCP")
    ap.add_argument("--file-store-path", type=str, default=None, help="Ruta compartida (ej. Z:\\store.pt)")

    args = ap.parse_args()

    cfg = load_cfg(args.config)
    set_seed(cfg["train"].get("seed", 1337))

    backend = args.dist_backend or ("nccl" if torch.cuda.is_available() and not is_win() else "gloo")
    rank, world_size, local_rank = manual_setup_distributed(
        backend=backend,
        rank=int(args.rank),
        world_size=int(args.world_size),
        master_addr=args.master_addr,
        master_port=int(args.master_port) if args.master_port else None,
        use_file_store=bool(args.use_file_store),
        file_store_path=args.file_store_path,
        timeout_sec=int(os.environ.get("PG_TIMEOUT", "1800"))
    )
    distributed = world_size > 1

    # Device
    if torch.cuda.is_available():
        torch.cuda.set_device(local_rank)
        device = torch.device("cuda")
    else:
        device = torch.device("cpu")

    if is_main_process():
        print(f"Device: {device} | distributed={distributed} rank={rank} world={world_size}")
        if device.type == "cuda":
            print(f"CUDA: {torch.version.cuda}  cuDNN: {torch.backends.cudnn.version()}  GPUs: {torch.cuda.device_count()}")
            print(f"GPU[{torch.cuda.current_device()}]: {torch.cuda.get_device_name(torch.cuda.current_device())}")

    # Dataloaders
    train_dl, val_dl, req_dim = build_dataloaders(cfg, distributed)


    model_cfg = cfg["model"]
    model = PlaniaNet(
        in_ch=cfg["data"].get("channels", 3), req_dim=req_dim,
        num_room_classes=model_cfg.get("num_room_classes"),
        num_icon_classes=model_cfg.get("num_icon_classes"),
        heatmap_channels=model_cfg.get("heatmap_channels", 1),
        dropout=model_cfg.get("dropout", 0.15),
        backbone=model_cfg.get("backbone", "resnet34"),
        heads=model_cfg.get("heads", {}),
    ).to(device)

    if distributed:
        model = DDP(model, device_ids=[local_rank] if device.type == "cuda" else None)

    # Loss + optim + scheduler
    loss_cfg = cfg["loss"]
    criterion = CompositeLoss(
        room_seg_w=loss_cfg.get("room_seg_ce_weight", 1.0),
        icon_seg_w=loss_cfg.get("icon_seg_ce_weight", 1.0),
        hm_w=loss_cfg.get("joints_weight", 1.0),
        hm_pos_weight=loss_cfg.get("joints_pos_weight", 50.0),
        label_smoothing=loss_cfg.get("label_smoothing", 0.0)
    )

    lr = args.lr if args.lr is not None else cfg.get("optim", {}).get("lr", cfg.get("train", {}).get("lr", 3e-4))
    wd = cfg.get("optim", {}).get("weight_decay", cfg.get("train", {}).get("weight_decay", 1e-4))
    if is_main_process():
        print(f"LR={lr}  WD={wd}  BS={cfg['train']['batch_size']}")

    optimizer = AdamW(model.parameters(), lr=args.lr or cfg["optim"]["lr"], weight_decay=cfg["optim"]["weight_decay"])
    # --- LÓGICA PARA REANUDAR ENTRENAMIENTO ---
    start_epoch = 1
    if args.resume:
        if os.path.isfile(args.resume):
            print(f"Cargando checkpoint para reanudar: {args.resume}")
            checkpoint = torch.load(args.resume, map_location=device)
            
            # Cargar pesos del modelo
            state_dict = checkpoint['model']
            if list(state_dict.keys())[0].startswith('module.'):
                state_dict = {k[7:]: v for k, v in state_dict.items()}
            model.load_state_dict(state_dict)

            # Cargar estado del optimizador
            if 'optimizer' in checkpoint:
                optimizer.load_state_dict(checkpoint['optimizer'])
            
            # Cargar época
            if 'epoch' in checkpoint:
                start_epoch = checkpoint['epoch'] + 1
            
            print(f"Reanudando entrenamiento desde la época {start_epoch}")
        else:
            print(f"Advertencia: No se encontró el archivo de checkpoint en {args.resume}. Empezando desde cero.")
    if distributed:
        model = DDP(model, device_ids=[local_rank])
    scheduler = None
    sched_cfg = cfg.get("optim", {}).get("scheduler", {"type":"none"})
    epochs = int(args.epochs) if args.epochs is not None else int(cfg["train"]["epochs"])
    if sched_cfg.get("type") == "cosine":
        scheduler = CosineAnnealingLR(optimizer, T_max=epochs - start_epoch + 1)
    elif sched_cfg.get("type") == "step":
        scheduler = StepLR(optimizer, step_size=int(sched_cfg.get("step_size", 30)),
                           gamma=float(sched_cfg.get("gamma", 0.1)))

    # Logger (solo rank 0)
    run_name = args.run or datetime.now().strftime("%Y%m%d-%H%M%S")
    logger = CSV_TB_Logger(args.logdir, run_name) if is_main_process() else None

    # Fit
    fit(
        model, criterion, optimizer,
        train_loader=train_dl, val_loader=val_dl,
        device=device,
        epochs=epochs,
        start_epoch=start_epoch, 

        early_stop_patience=int(cfg["train"].get("early_stop_patience", 15)),
        amp=bool(cfg["train"].get("amp", True)),
        ckpt_dir=args.out,
        scheduler=scheduler,
        logger=logger
    )

if __name__ == "__main__":
    main()
