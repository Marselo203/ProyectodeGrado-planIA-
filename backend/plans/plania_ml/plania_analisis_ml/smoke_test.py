# plania_analisis_ml/smoke_test.py
import os
import tempfile
import torch
import torch.nn.functional as F
from torch import nn
from torch.utils.data import Dataset, DataLoader

# === Importa tus módulos del proyecto ===
from plans.plania_ml.plania_analisis_ml.floortrans.models import get_model
from plans.plania_ml.plania_analisis_ml.floortrans.losses import UncertaintyLoss
from plans.plania_ml.plania_analisis_ml.floortrans.metrics import runningScore, get_px_acc

# ------------------------------
# Config rápida del smoke test
# ------------------------------
H, W = 128, 128         # resolución pequeña para ir rápido
BATCH = 2               # minibatch mini
INPUT_SLICE = [21, 12, 11]    # [heatmaps, rooms, icons]
N_CLASSES = sum(INPUT_SLICE)  # 44
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')


class FakeCubiDataset(Dataset):
    """
    Dataset sintético que emula la estructura salida por tus loaders para CUBI:
    - image: Tensor [3, H, W] float32 (valores ~[-1, 1])
    - label: Tensor [21+2, H, W] => [heatmaps(21), rooms(1), icons(1)]
             * rooms contiene índices de clase en [0..11]
             * icons contiene índices de clase en [0..10]
    """
    def __init__(self, length=8, h=H, w=W, input_slice=INPUT_SLICE):
        self.length = length
        self.h, self.w = h, w
        self.hm, self.nr, self.ni = input_slice

    def __len__(self):
        return self.length

    def __getitem__(self, idx):
        # Imagen normalizada (aprox. [-1, 1])
        image = torch.randn(3, self.h, self.w, dtype=torch.float32)

        # Heatmaps muy dispersos (picos aleatorios)
        heatmaps = torch.zeros(self.hm, self.h, self.w, dtype=torch.float32)
        # Añadimos unos pocos puntos 1.0 por canal para no ser todo ceros
        with torch.no_grad():
            for c in range(self.hm):
                # 3 puntos por canal
                ys = torch.randint(0, self.h, (3,))
                xs = torch.randint(0, self.w, (3,))
                heatmaps[c, ys, xs] = 1.0

        # Rooms / Icons: canales únicos con índices de clase (como en tu val loop)
        rooms = torch.randint(0, self.nr, (self.h, self.w), dtype=torch.int64).float()
        icons = torch.randint(0, self.ni, (self.h, self.w), dtype=torch.int64).float()

        label = torch.cat([heatmaps, rooms.unsqueeze(0), icons.unsqueeze(0)], dim=0)
        return {'image': image, 'label': label}


def build_model_like_train():
    """
    Replica la lógica de train.py para 'hg_furukawa_original':
      - Se crea con 51 para poder cargar pesos preentrenados (si existieran).
      - Luego se reemplaza la cabeza a N_CLASSES (44).
    """
    model = get_model('hg_furukawa_original', 51)

    # Reemplazar cabeza a 44 clases: 21 (HM) + 12 (rooms) + 11 (icons)
    model.conv4_ = nn.Conv2d(256, N_CLASSES, kernel_size=1, bias=True)
    model.upsample = nn.ConvTranspose2d(N_CLASSES, N_CLASSES, kernel_size=4, stride=4)
    # Inicialización estándar
    nn.init.kaiming_normal_(model.conv4_.weight, mode='fan_out', nonlinearity='relu')
    nn.init.constant_(model.conv4_.bias, 0)
    if hasattr(model.upsample, "weight") and model.upsample.weight is not None:
        nn.init.kaiming_normal_(model.upsample.weight, mode='fan_out', nonlinearity='relu')
    if hasattr(model.upsample, "bias") and model.upsample.bias is not None:
        nn.init.constant_(model.upsample.bias, 0)

    return model


def save_ckpt(path, epoch, model, crit, opt):
    torch.save({
        'epoch': epoch,
        'model_state': model.state_dict(),
        'criterion_state': crit.state_dict() if hasattr(crit, 'state_dict') else None,
        'optimizer_state': opt.state_dict(),
    }, path)


def load_ckpt(path, model, crit, opt, map_location=DEVICE):
    ckpt = torch.load(path, map_location=map_location)
    model.load_state_dict(ckpt['model_state'])
    if ckpt.get('criterion_state') and hasattr(crit, 'load_state_dict'):
        crit.load_state_dict(ckpt['criterion_state'])
    if ckpt.get('optimizer_state') and opt is not None:
        opt.load_state_dict(ckpt['optimizer_state'])
    return int(ckpt.get('epoch', 0))


def main():
    print("== Smoke test de entrenamiento ==")

    # 1) DataLoader mínimo (sin multiprocesos para evitar problemas en Windows)
    ds = FakeCubiDataset(length=4)
    loader = DataLoader(ds, batch_size=BATCH, shuffle=True, num_workers=0, pin_memory=False)
    print("[OK] DataLoader sintético inicializado")

    # 2) Modelo y criterio como en train.py
    model = build_model_like_train().to(DEVICE)
    crit = UncertaintyLoss(input_slice=INPUT_SLICE)
    opt = torch.optim.Adam([
        {'params': model.parameters(), 'lr': 1e-3},
        {'params': crit.parameters(), 'lr': 1e-3},
    ], eps=1e-8, betas=(0.9, 0.999))
    print("[OK] Modelo + UncertaintyLoss + Optimizer")

    # Sanity check de canales de salida
    with torch.no_grad():
        x = torch.randn(BATCH, 3, H, W, device=DEVICE)
        y = model(x)
        assert y.shape[1] == N_CLASSES, f"Salida del modelo {y.shape[1]} canales != {N_CLASSES}"
    print("[OK] Forward shape check (salida=44 canales)")

    # 3) Un paso de entrenamiento
    model.train()
    batch = next(iter(loader))
    images = batch['image'].to(DEVICE)
    labels = batch['label'].to(DEVICE)

    y = model(images)
    loss = crit(y, labels)
    loss.backward()
    opt.step()
    opt.zero_grad(set_to_none=True)
    print(f"[OK] Paso de entrenamiento - loss={float(loss):.4f}")

    # 4) Validación rápida + métricas
    model.eval()
    with torch.no_grad():
        y = model(images)
        # Ajusta labels al tamaño de salida (como en tu val loop)
        labels_rsz = F.interpolate(labels, size=y.shape[2:], mode='nearest')
        # Métricas por clases (rooms e icons)
        room_pred = y[0, INPUT_SLICE[0]:INPUT_SLICE[0]+INPUT_SLICE[1]].argmax(0).cpu().numpy()
        room_gt   = labels_rsz[0, INPUT_SLICE[0]].cpu().numpy()
        icon_pred = y[0, INPUT_SLICE[0]+INPUT_SLICE[1]:].argmax(0).cpu().numpy()
        icon_gt   = labels_rsz[0, INPUT_SLICE[0]+1].cpu().numpy()

        rs_room = runningScore(INPUT_SLICE[1])
        rs_icon = runningScore(INPUT_SLICE[2])
        rs_room.update(room_gt, room_pred)
        rs_icon.update(icon_gt, icon_pred)
        room_score, _ = rs_room.get_scores()
        icon_score, _ = rs_icon.get_scores()
        # Ahora (4D): pasa batch completo
        _ = get_px_acc(y, labels_rsz, INPUT_SLICE, 0)
  # simple smoke de utilidad
    print(f"[OK] Validación rápida - Acc(Room)={room_score.get('Mean Acc', 0):.3f}, "
          f"Acc(Icon)={icon_score.get('Mean Acc', 0):.3f}")

    # 5) Guardar y recargar checkpoint
    ckpt_dir = tempfile.mkdtemp(prefix="smoke_ckpt_")
    ckpt_path = os.path.join(ckpt_dir, "test.pth")
    save_ckpt(ckpt_path, epoch=1, model=model, crit=crit, opt=opt)

    # Crea modelo/criterio/opt nuevos y recarga
    model2 = build_model_like_train().to(DEVICE)
    crit2 = UncertaintyLoss(input_slice=INPUT_SLICE)
    opt2 = torch.optim.Adam([
        {'params': model2.parameters(), 'lr': 1e-3},
        {'params': crit2.parameters(), 'lr': 1e-3},
    ], eps=1e-8, betas=(0.9, 0.999))
    epoch_loaded = load_ckpt(ckpt_path, model2, crit2, opt2)
    print(f"[OK] Checkpoint guardado y cargado (epoch={epoch_loaded}) en {ckpt_path}")

    print("=== TODO OK: flujo completo verificado ===")


if __name__ == "__main__":
    main()
