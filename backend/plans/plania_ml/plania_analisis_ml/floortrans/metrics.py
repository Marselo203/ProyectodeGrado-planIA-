#plans/plania_ml/plania_analisis_ml/floortrans/metrics.py
# Adapted from score written by wkentaro and meetshah1995
# https://github.com/wkentaro/pytorch-fcn/blob/master/torchfcn/utils.py
# https://github.com/meetshah1995/pytorch-semseg/blob/master/ptsemseg/metrics.py

from copy import deepcopy
import numpy as np
import math
import torch
from torch.nn.functional import sigmoid, softmax, interpolate
from skimage import draw
from  plans.plania_ml.plania_analisis_ml.floortrans import post_prosessing
from  plans.plania_ml.plania_analisis_ml.floortrans.loaders.augmentations import RotateNTurns
from  plans.plania_ml.plania_analisis_ml.floortrans.plotting import shp_mask
from skimage import transform  # <- agrégalo
from plania_analisis_ml.exports.svg_export_plania import (
    stitch_from_label_tiles, stitch_from_prob_tiles, export_svg_from_labelmap
)


class runningScore(object):
    def __init__(self, n_classes):
        self.n_classes = n_classes
        self.confusion_matrix = np.zeros((n_classes, n_classes))

    def _fast_hist(self, label_true, label_pred, n_class):
        mask = (label_true >= 0) & (label_true < n_class)
        hist = np.bincount(
            n_class * label_true[mask].astype(int) + label_pred[mask],
            minlength=n_class ** 2,
        ).reshape(n_class, n_class)
        return hist

    def update(self, label_trues, label_preds):
        for lt, lp in zip(label_trues, label_preds):
            self.confusion_matrix += self._fast_hist(
                lt.flatten(), lp.flatten(), self.n_classes
            )

    def get_scores(self):
        """Returns accuracy score evaluation result.
            - overall accuracy
            - mean accuracy
            - mean IU
            - fwavacc
        """
        hist = self.confusion_matrix
        acc = np.diag(hist).sum() / hist.sum()
        acc_cls = np.diag(hist) / hist.sum(axis=1)
        class_list = [str(i) for i in range(self.n_classes)]
        cls_acc = dict(zip(class_list, acc_cls))
        acc_cls = np.nanmean(acc_cls)
        iu = np.diag(hist) / (hist.sum(axis=1) + hist.sum(axis=0) - np.diag(hist))
        mean_iu = np.nanmean(iu)
        freq = hist.sum(axis=1) / hist.sum()
        fwavacc = (freq[freq > 0] * iu[freq > 0]).sum()
        cls_iu = dict(zip(class_list, iu))

        return (
            {
                "Overall Acc": acc,
                "Mean Acc": acc_cls,
                "FreqW Acc": fwavacc,
                "Mean IoU": mean_iu,
            },
            {
                "Class IoU": cls_iu,
                "Class Acc": cls_acc
            }
        )

    def reset(self):
        self.confusion_matrix = np.zeros((self.n_classes, self.n_classes))


def up_sample_predictions(pred, size):
    width = size[1]
    height = size[0]
    pred_count, channels, pred_height, pred_width = pred.shape

    if width > height:
        ratio_of_pad = (1 - float(height) / float(width)) / 2.0
        pad = int(math.floor(pred_height * ratio_of_pad))
        pred = pred[:, :, pad:-pad, :]
    else:
        ratio_of_pad = (1 - float(width) / float(height)) / 2.0
        pad = int(math.floor(pred_width * ratio_of_pad))
        pred = pred[:, :, :, pad:-pad]

    # In the paper they use bi-cubic interpolation here also...
    # Don't understand why
    pred = transform.resize(pred, (pred_count, channels, height, width),
                            order=3, mode='constant', anti_aliasing=False)

    return pred


def get_px_acc(pred, target, input_slice, sub=1):
    """
    pred:   [B,C,H,W] o [C,H,W]
    target: [B,C,H,W] o [C,H,W]
    input_slice = [21, 12, 11]  # [heatmaps, rooms, icons]
    Devuelve (#pix aciertos rooms, #pix aciertos icons) como tensores.
    """
    # Normaliza a 4D
    if pred.dim() == 3:
        pred = pred.unsqueeze(0)
    if target.dim() == 3:
        target = target.unsqueeze(0)
    if pred.dim() != 4 or target.dim() != 4:
        raise ValueError("pred y target deben ser [B,C,H,W]")

    device = pred.device
    hm_ch, rooms_ch, icons_ch = input_slice
    total_ch = hm_ch + rooms_ch + icons_ch

    if pred.shape[1] != total_ch:
        raise ValueError(f"Canales de pred ({pred.shape[1]}) != {total_ch} (21+12+11)")

    # Divide por canales (dim=1)
    heatmap_pred, rooms_pred, icons_pred = torch.split(pred, [hm_ch, rooms_ch, icons_ch], dim=1)

    # Clases por píxel
    rooms_pred_cls = rooms_pred.softmax(1).argmax(1)  # [B,H,W]
    icons_pred_cls = icons_pred.softmax(1).argmax(1)  # [B,H,W]

    # Targets: canales 21 (rooms) y 22 (icons) del tensor label
    rooms_target = target[:, hm_ch, :, :].to(device).long() - sub
    icons_target = target[:, hm_ch + 1, :, :].to(device).long() - sub

    rooms_pos = (rooms_pred_cls == rooms_target).sum()
    icons_pos = (icons_pred_cls == icons_target).sum()
    return rooms_pos, icons_pos

def pixel_accuracy(label, pred):
    total_px = label.shape[0] * label.shape[1]
    sum_correct = np.equal(label, pred).sum()

    return float(sum_correct) / float(total_px)


def polygons_to_tensor(polygons_val, types_val, room_polygons_val, room_types_val, size, split=[12, 11]):
    ten = np.zeros((sum(split), size[0], size[1]))

    for i, pol_type in enumerate(room_types_val):
        mask = shp_mask(room_polygons_val[i], np.arange(size[1]), np.arange(size[0]))
        ten[pol_type['class']][mask] = 1

    for i, pol_type in enumerate(types_val):
        if pol_type['type'] == 'icon':
            d = split[0]
        else:
            d = 0
        jj, ii = draw.polygon(polygons_val[i][:, 1], polygons_val[i][:, 0])
        ten[pol_type['class'] + d][jj, ii] = 1

    return ten


def get_evaluation_tensors(val, model, split, logger, rotate=True, n_classes=44):
    images_val = val['image'].cuda()
    labels_val = val['label']
    height = labels_val.shape[2]
    width = labels_val.shape[3]
    img_size = (height, width)

    if rotate:
        rot = RotateNTurns()
        rotations = [(0, 0), (1, -1), (2, 2), (-1, 1)]
        pred_count = len(rotations)
        prediction = torch.zeros([pred_count, n_classes, height, width])
        for i, r in enumerate(rotations):
            forward, back = r
            # We rotate first the image
            rot_image = rot(images_val, 'tensor', forward)
            pred = model(rot_image)
            # We rotate prediction back
            pred = rot(pred, 'tensor', back)
            # We fix heatmaps
            pred = rot(pred, 'points', back)
            # We make sure the size is correct
            pred = interpolate(pred, size=(height, width), mode='bilinear', align_corners=True)
            # We add the prediction to output
            prediction[i] = pred[0]
            logger.info("flip: " + str(i))

        prediction = torch.mean(prediction, 0, True)
    else:
        prediction = model(images_val)

    heatmaps_val, rooms_val, icons_val = post_prosessing.split_validation(
        labels_val, img_size, split
    )
    heatmaps, rooms, icons = post_prosessing.split_prediction(
        prediction, img_size, split)
    
    rooms_seg = np.argmax(rooms, axis=0)
    icons_seg = np.argmax(icons, axis=0)

    all_opening_types = [1, 2]  # Window, Door
    polygons, types, room_polygons, room_types = post_prosessing.get_polygons(
        (heatmaps, rooms, icons), 0.4, all_opening_types)
    logger.info("Prediction post processing done")

    predicted_classes = polygons_to_tensor(
        polygons, types, room_polygons, room_types, img_size)
    
    pol_rooms = np.argmax(predicted_classes[:split[1]], axis=0)
    pol_icons = np.argmax(predicted_classes[split[1]:], axis=0)
    
    
    return labels_val[0, 21:].data.numpy(), np.concatenate(([rooms_seg], [icons_seg]), axis=0), np.concatenate(([pol_rooms], [pol_icons]), axis=0)
def build_label_map_for_svg(rooms_seg: np.ndarray, icons_seg: np.ndarray) -> np.ndarray:
    """
    Combina rooms (H×W) + icons (H×W) en un único mapa de etiquetas (H×W) para exportar a SVG.
    Regla simple: priorizar íconos que realmente son geometrías (Door/Window) y dejar lo demás como espacio.
    Ajusta los IDs según tu dataset si difieren.
    """
    label_map = rooms_seg.copy().astype(np.int32)

    # ==== Ajusta estos IDs a tu codificación real ====
    ICON_ID_WINDOW = 1   # en tu 'icon_classes': 1 == Window
    ICON_ID_DOOR   = 2   # 2 == Door
    # Rooms de ejemplo en plotting.py:
    # 0: Background | 1: Outdoor | 2: Wall | 3: Kitchen | 4: Living Room | 5: Bed Room | 6: Bath
    # 7: Entry | 8: Railing | 9: Storage | 10: Garage | 11: Undefined

    # Para superponer ventanas/puertas sobre rooms:
    door_mask   = (icons_seg == ICON_ID_DOOR)
    window_mask = (icons_seg == ICON_ID_WINDOW)

    # Puedes codificar DOOR/WINDOW con IDs altos (p.e. 100, 101) para mapearlos luego a <Door>/<Window>
    # así no pisas los IDs de room.
    DOOR_CLASS_ID   = 100
    WINDOW_CLASS_ID = 101

    label_map[door_mask]   = DOOR_CLASS_ID
    label_map[window_mask] = WINDOW_CLASS_ID
    return label_map