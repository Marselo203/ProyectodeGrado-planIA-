# plans/plania_ml/plania_analisis_ml/EJEMPLO.py

import os
import torch
import torch.nn.functional as F
import numpy as np
import matplotlib.pyplot as plt
import matplotlib
import matplotlib.colors as colors

from torch.utils.data import DataLoader
from PIL import Image

from plans.plania_ml.plania_analisis_ml.floortrans.models import get_model
from plans.plania_ml.plania_analisis_ml.floortrans.loaders import (
    FloorplanSVG,
    DictToTensor,
    Compose,
    RotateNTurns,
)

# ✅ Módulos de postproceso y rasterización
from plans.plania_ml.plania_analisis_ml.floortrans.post_prosessing import (
    split_prediction,
    get_polygons,
)
from plans.plania_ml.plania_analisis_ml.floortrans.plotting import polygons_to_image

from scipy.ndimage import label as cc_label, binary_opening, binary_closing, binary_fill_holes

try:
    from plania_analisis_ml.exports.svg_mapping import CLASS_ID_2_SVG
except Exception:
    # Fallback mínimo (ajústalo a tus IDs reales si difieren)
    CLASS_ID_2_SVG = {
        1: ("Space", "Outdoor"),
        2: ("Wall", "External"),
        3: ("Space", "Kitchen"),
        4: ("Space", "LivingRoom"),
        5: ("Space", "Bedroom"),
        6: ("Space", "Bath"),
        7: ("Space", "Entry"),
        8: ("Railing", "Railing"),
        9: ("Space", "Storage"),
        10: ("Space", "Garage"),
        11: ("Space", "Undefined"),
        100: ("Door", "Swing"),
        101: ("Window", "Regular"),
    }

# (Opcional) si existe en metrics.py se usa, si no, se define aquí
try:
    from plania_analisis_ml.floortrans.metrics import build_label_map_for_svg
except Exception:
    def build_label_map_for_svg(rooms_seg: np.ndarray, icons_seg: np.ndarray) -> np.ndarray:
        """
        Combina rooms (H×W) + icons (H×W) en un único mapa de etiquetas (H×W) para exportar a SVG.
        Prioriza puertas/ventanas sobre rooms. Ajusta IDs según tu dataset real.
        """
        label_map = rooms_seg.copy().astype(np.int32)
        ICON_ID_WINDOW = 1  # en tus icon_classes: 1=Window
        ICON_ID_DOOR = 2    # 2=Door
        DOOR_CLASS_ID = 100
        WINDOW_CLASS_ID = 101
        label_map[icons_seg == ICON_ID_DOOR] = DOOR_CLASS_ID
        label_map[icons_seg == ICON_ID_WINDOW] = WINDOW_CLASS_ID
        return label_map

print(f"Matplotlib version: {matplotlib.__version__}")

# === Clases en español y mapa de colores ===
room_classes = [
    "Fondo", "Exterior", "Muro", "Cocina", "Sala de Estar", "Dormitorio",
    "Baño", "Entrada", "Barandilla", "Almacén", "Garaje", "Indefinido",
]
icon_classes = [
    "Sin Icono", "Ventana", "Puerta", "Armario", "Electrodoméstico",
    "Inodoro", "Lavabo", "Banco de Sauna", "Chimenea", "Bañera",
    "Salida de Humo",
]

CPOOL_ROOMS = [
    "#DCDCDC", "#b3de69", "#000000", "#8dd3c7", "#fdb462",
    "#fccde5", "#80b1d3", "#808080", "#fb8072", "#696969",
    "#577a4d", "#ffffb3",
]
CPOOL_ICONS = [
    "#DCDCDC", "#8dd3c7", "#b15928", "#fdb462", "#ffff99",
    "#fccde5", "#80b1d3", "#808080", "#fb8072", "#696969",
    "#577a4d",
]

# Mapa centralizado para la leyenda (ignora "Fondo" y "Sin Icono")
COLOR_MAP_ES = {
    "Habitaciones": {
        label: color for label, color in zip(room_classes[1:], CPOOL_ROOMS[1:])
    },
    "Iconos": {
        "Ventana": "#8dd3c7",  # mismo que CPOOL_ICONS[1]
        "Puerta": "#b15928",   # mismo que CPOOL_ICONS[2]
    },
}

# IDs de iconos (coherentes con tu entrenamiento)
ICON_ID_WINDOW = 1  # Ventana
ICON_ID_DOOR = 2    # Puerta


def _poly_area(poly) -> float:
    """Área aproximada de un polígono dado como np.ndarray Nx2."""
    coords = np.asarray(poly, dtype=float)
    if coords.shape[0] < 3:
        return 0.0
    x = coords[:, 0]
    y = coords[:, 1]
    return float(0.5 * np.abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


class FloorplanPostprocessor:
    def __init__(self, model_path, n_classes=44, device="cuda", thresh=0.30):
        self.device = torch.device(device if torch.cuda.is_available() else "cpu")
        self.n_classes = n_classes
        # split = [heatmaps_channels, room_channels, icon_channels]
        self.split = [21, 12, 11]
        self.thresh = float(thresh)
        self.opening_types = [1, 2]  # IDs de puertas/ventanas para get_polygons
        self.model = self._load_model(model_path)
        self.rot = RotateNTurns()
        self.cmap_rooms, self.cmap_icons = self._create_colormaps()
        self.dataset = None
        self.dataloader = None
        self.data_iter = None

    def _load_model(self, model_path):
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"No se encuentra el modelo: {model_path}")
        # Modelo base
        model = get_model("hg_furukawa_original", 51)
        model.conv4_ = torch.nn.Conv2d(256, self.n_classes, bias=True, kernel_size=1)
        model.upsample = torch.nn.ConvTranspose2d(
            self.n_classes, self.n_classes, kernel_size=4, stride=4
        )
        ckpt = torch.load(model_path, map_location=self.device)
        if "model_state" in ckpt:
            model.load_state_dict(ckpt["model_state"])
        else:
            model.load_state_dict(ckpt)
        model.eval().to(self.device)
        print(f"Model loaded from {model_path}")
        return model

    def _create_colormaps(self):
        return colors.ListedColormap(CPOOL_ROOMS), colors.ListedColormap(CPOOL_ICONS)

    # ---------------------------------------------------------
    # Datos (para modo batch / experimento)
    # ---------------------------------------------------------
    def load_data(self, data_folder, data_file="test_final.txt"):
        data_file_path = os.path.join(data_folder, data_file)
        if not os.path.exists(data_file_path):
            raise FileNotFoundError(
                f"No se encuentra el archivo de datos: {data_file_path}"
            )

        with open(data_file_path, "r") as f:
            # Normalizar rutas (slash, sin duplicados)
            valid_lines = [
                line.strip().replace("\\", "/").replace("//", "/")
                for line in f
                if line.strip()
            ]

        if not valid_lines:
            raise ValueError(
                f"El archivo {data_file} está vacío o no tiene rutas válidas"
            )

        print(f"Cargando datos desde: {data_folder}")
        print(f"Archivo de datos: {data_file}")
        print(f"Total de muestras en {data_file}: {len(valid_lines)}")

        # Mostrar primeras rutas para debug
        for i, line in enumerate(valid_lines[:3]):
            normalized_line = line.replace("\\", "/").replace("//", "/")
            full_dir_path = os.path.join(data_folder, normalized_line)
            expected_image_path = os.path.join(full_dir_path, "F1_scaled.png")

            dir_exists = "✅" if os.path.exists(full_dir_path) else "❌"
            img_exists = "✅" if os.path.exists(expected_image_path) else "❌"
            print(f"  {i+1}: Directorio {dir_exists} - Imagen {img_exists}")
            print(f"     Ruta: {normalized_line}")
            print(f"     Imagen esperada: {expected_image_path}")

        # Crear archivo temporal normalizado
        temp_data_file = "test_final_normalized.txt"
        temp_data_path = os.path.join(data_folder, temp_data_file)
        with open(temp_data_path, "w") as f:
            for line in valid_lines:
                f.write(line.replace("\\", "/").replace("//", "/") + "\n")

        # Dataset + dataloader
        self.dataset = FloorplanSVG(
            data_folder,
            temp_data_file,
            format="txt",
            original_size=True,
        )
        self.dataloader = DataLoader(self.dataset, batch_size=1, num_workers=0)
        self.data_iter = iter(self.dataloader)

    def get_next_sample(self):
        if self.data_iter is None:
            return None
        try:
            return next(self.data_iter)
        except StopIteration:
            print("No more samples")
            return None
        except Exception as e:
            print(f"Error al cargar sample: {e}")
            try:
                self.data_iter = iter(self.dataloader)
                return next(self.data_iter)
            except Exception:
                return None

    # ---------------------------------------------------------
    # Preprocesado manual de una imagen (para API/export_predictions)
    # ---------------------------------------------------------
    def preprocess_single_image(self, image_path: str) -> torch.Tensor:
        """
        Carga una imagen desde disco y la convierte en tensor [1,3,H,W] normalizado 0-1.
        (Versión simple; si quieres, aquí puedes replicar el mismo pipeline que FloorplanSVG).
        """
        img = Image.open(image_path).convert("RGB")
        arr = np.array(img).astype("float32") / 255.0  # [H,W,3]
        tensor = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0)  # [1,3,H,W]
        return tensor

    # ---------------------------------------------------------
    # Inferencia
    # ---------------------------------------------------------
    def predict(self, image: torch.Tensor, multi_scale: bool = True) -> torch.Tensor:
        """
        image: tensor [1,3,H,W] en self.device
        Retorna: prediction [1,C,H,W]

        Estrategia Multi-Scale TTA:
          - 3 escalas x 4 rotaciones x 2 (flip) = 24 predicciones promediadas
          - Produce segmentaciones más estables y bordes más limpios.
        """
        with torch.no_grad():
            height, width = image.shape[2], image.shape[3]
            rotations = [(0, 0), (1, -1), (2, 2), (-1, 1)]

            # Multi-scale: el modelo fue entrenado a 256x256
            # Probar con escalas cercanas al tamano de entrenamiento
            scales = [0.75, 1.0, 1.25] if multi_scale else [1.0]

            all_preds: list = []

            for scale in scales:
                sH = max(64, int(height * scale))
                sW = max(64, int(width  * scale))

                if scale != 1.0:
                    scaled_img = F.interpolate(
                        image, size=(sH, sW),
                        mode="bilinear", align_corners=True
                    )
                else:
                    scaled_img = image

                for forward, back in rotations:
                    # -- Prediccion normal --
                    rot_img = self.rot(scaled_img, "tensor", forward)
                    pred = self.model(rot_img)
                    pred = self.rot(pred, "tensor", back)
                    pred = self.rot(pred, "points", back)
                    pred = F.interpolate(
                        pred, size=(height, width),
                        mode="bilinear", align_corners=True
                    )
                    all_preds.append(pred[0])

                    # -- Flip horizontal (espejo) --
                    flipped = torch.flip(rot_img, dims=[3])
                    pred_f = self.model(flipped)
                    pred_f = torch.flip(pred_f, dims=[3])
                    pred_f = self.rot(pred_f, "tensor", back)
                    pred_f = self.rot(pred_f, "points", back)
                    pred_f = F.interpolate(
                        pred_f, size=(height, width),
                        mode="bilinear", align_corners=True
                    )
                    all_preds.append(pred_f[0])

            # Promediar todas las predicciones (igualpeso)
            prediction = torch.stack(all_preds).mean(dim=0, keepdim=True)
            return prediction

    # ---------------------------------------------------------
    # Poligonización “full” → mapas por clase limpios
    # ---------------------------------------------------------
    def polygonize(self, prediction, th=0.18, min_fraction=0.15):
        """
        Devuelve (pol_room_seg, pol_icon_seg) a resolución completa.
        - Usa split_prediction + get_polygons
        - Limpieza de ruido mediante componentes conectados
        - Ajuste de umbral si la cobertura es muy baja
        """
        with torch.no_grad():
            H, W = prediction.shape[2], prediction.shape[3]
            img_size = (H, W)

            # 1) Separar mapas
            heatmaps, rooms, icons = split_prediction(prediction, img_size, self.split)

            # 2) Poligonizar
            polygons, types, room_polygons, room_types = get_polygons(
                (heatmaps, rooms, icons), th, self.opening_types
            )

            # 3) Pasar a mapas por clase (rooms/icons)
            pol_room_seg, pol_icon_seg = polygons_to_image(
                polygons, types, room_polygons, room_types, H, W
            )

            # 3b) Filtrar píxeles con confianza baja (Strategy C)
            # rooms es un tensor [C, H, W] de logits -> softmax -> max prob
            try:
                room_logits = prediction[0, self.split[0]:self.split[0]+self.split[1]]  # [12, H, W]
                room_logits_rs = F.interpolate(
                    room_logits.unsqueeze(0), size=(H, W),
                    mode="bilinear", align_corners=True
                )[0]  # [12, H, W]
                room_probs = torch.softmax(room_logits_rs, dim=0)  # [12, H, W]
                max_conf, _ = room_probs.max(dim=0)                # [H, W]
                low_conf = (max_conf < 0.40).cpu().numpy()         # umbral 40%
                pol_room_seg[low_conf] = 0  # píxeles ambiguos -> fondo
            except Exception as _e_conf:
                pass  # fallback silencioso si la forma no coincide

            # 4) Limpieza morfológica por clase de room
            struct5 = np.ones((5, 5), dtype=bool)
            for cls_id in range(1, 12):  # 0 = fondo, se ignora
                mask = (pol_room_seg == cls_id)
                if not mask.any():
                    continue
                # Opening elimina regiones pequeñas aisladas
                mask = binary_opening(mask, structure=struct5, iterations=1)
                # Closing llena huecos internos pequeños
                mask = binary_closing(mask, structure=struct5, iterations=1)
                # Rellenar agujeros internos residuales
                mask = binary_fill_holes(mask)
                pol_room_seg[pol_room_seg == cls_id] = 0
                pol_room_seg[mask] = cls_id

            # 5) Limpieza por tamaño relativo de componentes conectados
            total_px = H * W
            area_thr = max(200, int(total_px * 0.002))   # 0.2% (antes era 0.05%)
            for seg in (pol_room_seg, pol_icon_seg):
                cc, n = cc_label(seg > 0)
                for k in range(1, n + 1):
                    if (cc == k).sum() < area_thr:
                        seg[cc == k] = 0

            # 6) Si la cobertura de rooms es muy baja, reintentar con umbrales menores
            covered = (pol_room_seg > 0).sum() / float(total_px)
            if covered < min_fraction:
                for th_try in (0.15, 0.12, 0.10):
                    polygons, types, room_polygons, room_types = get_polygons(
                        (heatmaps, rooms, icons), th_try, self.opening_types
                    )
                    pol_room_seg, pol_icon_seg = polygons_to_image(
                        polygons, types, room_polygons, room_types, H, W
                    )
                    covered = (pol_room_seg > 0).sum() / float(total_px)
                    if covered >= min_fraction:
                        break

            return pol_room_seg, pol_icon_seg

    # ---------------------------------------------------------
    # Salida vectorial para el RV (puede usarse directo si quieres)
    # ---------------------------------------------------------
    def get_polygon_data_for_rv(self, prediction, th: float = 0.18):
        """
        Versión ligera de polygonize, pero devolviendo directamente
        las geometrías vectoriales que necesitamos para el SVG del RV:

        - room_polygons, room_types
        - wall_polygons
        - door_polygons
        - window_polygons

        Además aplica un filtro de área para quitar rooms muy pequeños (ruido).
        """
        with torch.no_grad():
            H, W = prediction.shape[2], prediction.shape[3]
            img_size = (H, W)

            heatmaps, rooms, icons = split_prediction(prediction, img_size, self.split)

            polygons, types, room_polygons, room_types = get_polygons(
                (heatmaps, rooms, icons), th, self.opening_types
            )

        # --- Separar walls / doors / windows ---
        wall_polygons = []
        door_polygons = []
        window_polygons = []

        for poly, info in zip(polygons, types):
            if not isinstance(info, dict):
                continue

            t_type = info.get("type")
            cls_id = info.get("class")

            if t_type == "wall":
                wall_polygons.append(poly)
            elif t_type == "icon":
                # Icon classes: 1 = Window, 2 = Door
                if cls_id == ICON_ID_DOOR:
                    door_polygons.append(poly)
                elif cls_id == ICON_ID_WINDOW:
                    window_polygons.append(poly)

        # --- Limpieza de rooms pequeños ---
        total_area = sum(_poly_area(p) for p in room_polygons) or 1.0
        min_room_area = total_area * 0.01  # quita ~1% más chico

        room_polygons_clean = []
        room_types_clean = []
        for poly, info in zip(room_polygons, room_types):
            if _poly_area(poly) < min_room_area:
                continue
            room_polygons_clean.append(poly)
            room_types_clean.append(info)

        return (
            room_polygons_clean,
            room_types_clean,
            wall_polygons,
            door_polygons,
            window_polygons,
        )

    # ---------------------------------------------------------
    # Mapas de segmentación “raw” (para visualización)
    # ---------------------------------------------------------
    def get_segmentation_maps(self, prediction):
        height, width = prediction.shape[2], prediction.shape[3]
        prediction = F.interpolate(
            prediction,
            size=(height, width),
            mode="bilinear",
            align_corners=False,
        ).squeeze()
        heatmaps, rooms, icons = torch.split(prediction, self.split, 0)
        icons = F.softmax(icons, 0)
        rooms = F.softmax(rooms, 0)
        heatmaps = heatmaps.cpu().data.numpy()
        icons = icons.cpu().data.numpy()
        rooms = rooms.cpu().data.numpy()
        rooms_pred = np.argmax(rooms, axis=0)
        icons_pred = np.argmax(icons, axis=0)
        return rooms_pred, icons_pred, heatmaps, rooms, icons

    # ---------------------------------------------------------
    # Visualización de predicciones
    # ---------------------------------------------------------
    def plot_predictions(
        self,
        sample,
        prediction,
        sample_info: str = "",
        save_png: bool = False,
        output_dir: str = "out_predictions",
    ):
        image = sample["image"][0].cpu().numpy()
        np_img = np.moveaxis(image, 0, -1) / 2 + 0.5

        rooms_pred, icons_pred, heatmaps, rooms, icons = self.get_segmentation_maps(
            prediction
        )

        fig, axes = plt.subplots(2, 2, figsize=(20, 16))
        if sample_info:
            fig.suptitle(f"Predicción - {sample_info}", fontsize=20)

        axes[0, 0].imshow(np_img)
        axes[0, 0].set_title("Input Image", fontsize=16)
        axes[0, 0].axis("off")

        im1 = axes[0, 1].imshow(
            rooms_pred,
            cmap=self.cmap_rooms,
            vmin=0,
            vmax=len(room_classes) - 1,
        )
        axes[0, 1].set_title("Room Segmentation", fontsize=16)
        axes[0, 1].axis("off")

        im2 = axes[1, 0].imshow(
            icons_pred,
            cmap=self.cmap_icons,
            vmin=0,
            vmax=len(icon_classes) - 1,
        )
        axes[1, 0].set_title("Icon Segmentation", fontsize=16)
        axes[1, 0].axis("off")

        axes[1, 1].imshow(heatmaps[0], cmap="hot")
        axes[1, 1].set_title("Heatmap - Channel 0", fontsize=16)
        axes[1, 1].axis("off")

        plt.subplots_adjust(right=0.85, top=0.9)
        cbar_ax1 = fig.add_axes([0.88, 0.55, 0.02, 0.3])
        cbar1 = fig.colorbar(
            im1,
            cax=cbar_ax1,
            ticks=np.arange(len(room_classes)) + 0.5,
        )
        cbar1.ax.set_yticklabels(room_classes, fontsize=10)

        cbar_ax2 = fig.add_axes([0.88, 0.15, 0.02, 0.3])
        cbar2 = fig.colorbar(
            im2,
            cax=cbar_ax2,
            ticks=np.arange(len(icon_classes)) + 0.5,
        )
        cbar2.ax.set_yticklabels(icon_classes, fontsize=10)

        plt.tight_layout(rect=[0, 0, 0.85, 0.9])

        if save_png:
            os.makedirs(output_dir, exist_ok=True)
            sample_id = (
                sample_info.replace("/", "_").replace("\\", "_")
                if sample_info
                else f"sample_{id(sample)}"
            )
            png_path = os.path.join(output_dir, f"{sample_id}_prediction.png")
            plt.savefig(png_path, dpi=150, bbox_inches="tight")
            print(f"✅ PNG guardado → {png_path}")

        plt.show()
        plt.close()

        return rooms_pred, icons_pred


# --------------------------------------------------------------------
# Script de prueba (no lo usa Django, sólo tú para debug / experimentos)
# --------------------------------------------------------------------
def main():
    MODEL_PATH = "checkpoints/model_best_val_loss_var.pth"
    DATA_FOLDER = "plans/plania_ml/data"
    DATA_FILE = "test_final.txt"
    OUTPUT_DIR = "svg_exports"
    PNG_OUTPUT_DIR = "out_predictions"

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(PNG_OUTPUT_DIR, exist_ok=True)

    try:
        postprocessor = FloorplanPostprocessor(MODEL_PATH, thresh=0.30)
        postprocessor.load_data(DATA_FOLDER, DATA_FILE)
        processed_count = 0
        max_samples = 3

        while processed_count < max_samples:
            print(f"\n--- Procesando muestra {processed_count + 1} ---")
            sample = postprocessor.get_next_sample()
            if sample is None:
                print("No hay más muestras disponibles")
                break

            folder = sample["folder"][0] if "folder" in sample else f"sample_{processed_count + 1}"
            print(f"Carpeta: {folder}")

            image = sample["image"].to(postprocessor.device)
            print(f"Tamaño de imagen: {image.shape}")
            print("Realizando predicción...")
            prediction = postprocessor.predict(image)
            print(f"Tamaño de predicción: {prediction.shape}")

            print("Generando visualización...")
            rooms_pred, icons_pred = postprocessor.plot_predictions(
                sample,
                prediction,
                folder,
                save_png=True,
                output_dir=PNG_OUTPUT_DIR,
            )

            # Si quieres probar también la salida vectorial para RV aquí:
            # room_polygons, room_types, wall_polygons, door_polygons, window_polygons = (
            #     postprocessor.get_polygon_data_for_rv(prediction, th=0.18)
            # )

            print(f"✅ Muestra {processed_count + 1} procesada correctamente")
            processed_count += 1

        print(f"\n🎉 Procesamiento completado: {processed_count} muestras")
        print(f"📁 PNGs guardados en: {PNG_OUTPUT_DIR}")
        print(f"📁 Carpeta de trabajo de SVGs (si los generas aparte): {OUTPUT_DIR}")

    except Exception as e:
        print(f"❌ Error durante el procesamiento: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
