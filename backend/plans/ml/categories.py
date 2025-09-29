from collections import OrderedDict

# OJO: estos nombres deben coincidir con las clases del modelo que exportes
CLASS_COLORS = OrderedDict({
    "wall":      (0,   0, 255),   # rojo
    "door":      (0, 255, 255),   # amarillo
    "window":    (255,255,  0),   # celeste (BGR)
    "furniture": (0, 255,  0),    # verde
    "stairs":    (255,  0,255),   # magenta
    "elevator":  (128,  0,128),   # púrpura
    "table":     (255,128,  0),   # naranja
    "chair":     (0, 128,255),    # azul claro
})

# índice 0 suele ser background en segmentación
CLASSES = ["background"] + list(CLASS_COLORS.keys())
IDX_TO_NAME = {i:n for i,n in enumerate(CLASSES)}
NAME_TO_IDX = {n:i for i,n in IDX_TO_NAME.items()}

INTEREST_IDXS = {NAME_TO_IDX[n] for n in CLASS_COLORS.keys()}
