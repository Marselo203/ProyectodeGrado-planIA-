# plania_analisis_ml/floortrans/loaders/svg_loader.py
import os
import lmdb
import pickle
import cv2
import numpy as np
import torch
from torch.utils.data import Dataset
from numpy import genfromtxt
from plans.plania_ml.plania_analisis_ml.floortrans.loaders.house import House


class FloorplanSVG(Dataset):
    """
    Dataset para Floorplan con dos modos:
      - 'txt': lee PNG + SVG directamente desde disco y construye el sample on-the-fly
      - 'lmdb': lee samples ya preprocesados desde una base LMDB

    Notas importantes (Windows):
      * Para que funcione con DataLoader(num_workers>0), el LMDB se abre
        perezosamente por worker (lazy) y NO se guarda el env en el pickle.
    """

    def __init__(
        self,
        data_folder: str,
        data_file: str,
        is_transform: bool = True,
        augmentations=None,
        img_norm: bool = True,
        format: str = "txt",
        original_size: bool = False,
        lmdb_folder: str = "cubi_lmdb",
    ):
        self.data_folder = data_folder
        self.data_file = data_file
        self.img_norm = img_norm
        self.is_transform = is_transform
        self.augmentations = augmentations
        self.original_size = original_size

        # Nombres de archivos (sin slash inicial para usar os.path.join)
        self.image_file_name = "F1_scaled.png"
        self.org_image_file_name = "F1_original.png"
        self.svg_file_name = "model.svg"

        # Ruta LMDB (NO abrimos aquí para permitir pickle del dataset)
        self.format = format.lower()
        self.lmdb_path = os.path.join(self.data_folder, lmdb_folder.strip("/\\"))
        self.env = None  # se creará por worker cuando se necesite

        # Decide método de carga
        if self.format == "txt":
            self.get_data = self.get_txt
        elif self.format == "lmdb":
            # En LMDB el sample ya viene transformado; evitamos transforms dobles
            self.get_data = self.get_lmdb
            self.is_transform = False
        else:
            raise ValueError(f"Formato no soportado: {format}")

        # Carga la lista de carpetas desde el .txt
        list_path = os.path.join(self.data_folder, self.data_file)
        folders = genfromtxt(list_path, dtype=str)
        # genfromtxt puede devolver un escalar si solo hay una línea; forzamos array
        self.folders = np.atleast_1d(folders)

    # ---------- utilidades LMDB pickling-safe ----------

    def _ensure_env(self):
        """Abre el env de LMDB por worker en el primer acceso."""
        if self.env is None and self.format == "lmdb":
            # readonly + lock=False + readahead=False: seguro para múltiples readers
            self.env = lmdb.open(
                self.lmdb_path,
                readonly=True,
                lock=False,
                readahead=False,
                meminit=False,
                max_readers=2048,
            )

    def __getstate__(self):
        """Evita picklear el env de LMDB (no es picklable)."""
        state = self.__dict__.copy()
        state["env"] = None
        return state

    def __setstate__(self, state):
        """Restaura el estado; el env se abrirá al primer __getitem__."""
        self.__dict__.update(state)

    # ---------- Dataset API ----------

    def __len__(self):
        return len(self.folders)

    def __getitem__(self, index: int):
        sample = self.get_data(index)

        if self.augmentations is not None:
            sample = self.augmentations(sample)

        if self.is_transform:
            sample = self.transform(sample)

        return sample

    # ---------- Modos de lectura ----------

    def get_txt(self, index: int):
        folder_rel = self.folders[index]
        # Imagen escalada
        img_path = os.path.join(self.data_folder, folder_rel, self.image_file_name)
        fplan = cv2.imread(img_path, cv2.IMREAD_COLOR)
        if fplan is None:
            raise FileNotFoundError(f"No se pudo leer la imagen: {img_path}")
        fplan = cv2.cvtColor(fplan, cv2.COLOR_BGR2RGB)
        h, w, _ = fplan.shape
        # CHW
        fplan = np.moveaxis(fplan, -1, 0)  # [3, H, W]

        # Etiquetas desde SVG (seg + heatmaps)
        svg_path = os.path.join(self.data_folder, folder_rel, self.svg_file_name)
        house = House(svg_path, h, w)
        label = torch.from_numpy(house.get_segmentation_tensor().astype(np.float32))
        heatmaps = house.get_heatmap_dict()

        coef_width = 1.0
        if self.original_size:
            # Imagen original
            org_path = os.path.join(self.data_folder, folder_rel, self.org_image_file_name)
            fplan_org = cv2.imread(org_path, cv2.IMREAD_COLOR)
            if fplan_org is None:
                raise FileNotFoundError(f"No se pudo leer la imagen original: {org_path}")
            fplan_org = cv2.cvtColor(fplan_org, cv2.COLOR_BGR2RGB)
            H_org, W_org, _ = fplan_org.shape
            fplan_org = np.moveaxis(fplan_org, -1, 0)  # CHW

            # Reescalar labels al tamaño original
            label = label.unsqueeze(0)
            label = torch.nn.functional.interpolate(label, size=(H_org, W_org), mode="nearest")
            label = label.squeeze(0)

            coef_h = float(H_org) / float(h)
            coef_w = float(W_org) / float(w)
            for k, v in heatmaps.items():
                heatmaps[k] = [(int(round(x * coef_w)), int(round(y * coef_h))) for x, y in v]

            fplan = fplan_org
            coef_width = coef_w

        img = torch.from_numpy(fplan.astype(np.float32))  # [3, H, W]

        sample = {
            "image": img,
            "label": label,                      # tensor float32 [C, H, W]
            "folder": folder_rel,                # clave relativa (coincide con LMDB)
            "heatmaps": heatmaps,                # dict de puntos
            "scale": coef_width,                 # escala usada (útil para postproc)
        }
        return sample

    def get_lmdb(self, index: int):
        """Lee un sample pre-procesado del LMDB."""
        self._ensure_env()
        key = self.folders[index].encode("ascii", "ignore")
        with self.env.begin(write=False, buffers=True) as txn:
            data = txn.get(key)
            if data is None:
                raise KeyError(f"Clave no encontrada en LMDB: {self.folders[index]}")
            sample = pickle.loads(data)
        return sample

    # ---------- Transformación común ----------

    def transform(self, sample: dict):
        """
        Normaliza imagen a [-1, 1]. Mantiene tensors en float32, CHW.
        """
        fplan: torch.Tensor = sample["image"]  # [3, H, W], float32 0..255
        fplan = 2.0 * (fplan / 255.0) - 1.0
        sample["image"] = fplan.contiguous()
        return sample
