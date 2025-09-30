import os
import math
import random
import numpy as np
import tensorflow as tf
import cv2
from pathlib import Path

# ===== Config =====
# Definir los colores EXACTOS que se usaron en el script de generación de máscaras
# y asignarles un ID de clase numérico. El orden es importante.
# Asegúrate de que el background sea la clase 0.
CLASS_COLORS_HEX = {
    '#000000': 0,  # Fondo (negro si no se asignó color o es el color por defecto)
    '#FF0000': 1,  # Rojo puro (Wall)
    '#00FF00': 2,  # Verde (Door/Panel)
    '#0000FF': 3,  # Azul (Window)
    '#800000': 4,  # Rojo oscuro (Column)
    '#A52A2A': 5,  # Marrón (Furniture)
    '#FFFF00': 6,  # Amarillo (Stairs)
    '#FFA500': 7,  # Naranja (Railing)
    '#00FFFF': 8,  # Cyan (Bath)
    '#FF00FF': 9,  # Magenta (Bedroom)
    '#008000': 10, # Verde oscuro (Room general)
    '#800080': 11, # Púrpura (Kitchen)
    '#FFC0CB': 12, # Rosa (Dining)
    '#ADD8E6': 13, # Azul claro (Outdoor)
    '#DDA0DD': 14, # Ciruela (Patio)
    '#4682B4': 15, # Azul acero (Elevated)
}

# Invertir el diccionario para obtener el nombre de la clase
# (Opcional, si quieres tener los nombres de las clases)
CLASSES = {
    0: "background",
    1: "Wall",
    2: "Door_Panel",
    3: "Window",
    4: "Column",
    5: "Furniture",
    6: "Stairs",
    7: "Railing",
    8: "Bath",
    9: "Bedroom",
    10: "Room_General",
    11: "Kitchen",
    12: "Dining",
    13: "Outdoor",
    14: "Patio",
    15: "Elevated"
}

NUM_CLASSES = len(CLASSES) # Asegúrate de que esto sea correcto
IMG_DIR = Path("data/planseg/images")  # Esta es la carpeta donde se encuentran las imágenes
MSK_DIR = Path("data/planseg/masks")  # Esta es la carpeta donde se encuentran las máscaras
SPLIT_DIR = Path("data/planseg/splits")
OUT_DIR = Path("models/segmodel")  # Lo que tu backend carga
INPUT_SIZE = (512, 512)  # Ajustable
BATCH = 4
EPOCHS = 50
LR = 1e-3
AUG_ROTATE = True

# ===== Data loader =====
def hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

# Mapear los colores RGB a los IDs de clase
# Esto es crucial para la segmentación semántica
COLOR_TO_CLASS_ID = {hex_to_rgb(h): cid for h, cid in CLASS_COLORS_HEX.items()}

def read_id_list(split_file):
    # Cada línea es "ruta_imagen,ruta_mascara"
    pairs = []
    with open(split_file, "r") as f:
        for l in f:
            parts = l.strip().split(',')
            if len(parts) == 2:
                pairs.append((parts[0], parts[1]))
    return pairs

def load_pair(img_path, msk_path): # Ahora recibe directamente las rutas completas
    img = cv2.imread(img_path, cv2.IMREAD_COLOR)
    msk = cv2.imread(msk_path, cv2.IMREAD_COLOR) # Leer la máscara como color para el mapeo

    if img is None:
        raise FileNotFoundError(f"Imagen no encontrada: {img_path}")
    if msk is None:
        raise FileNotFoundError(f"Máscara no encontrada: {msk_path}")
    
    # Convertir la máscara de RGB a etiquetas de clase
    # La máscara es RGB, necesitamos convertir cada píxel RGB a su ID de clase
    h, w, _ = msk.shape
    segmented_mask = np.zeros((h, w), dtype=np.int32)

    for y in range(h):
        for x in range(w):
            pixel_color = tuple(msk[y, x]) # OpenCV lee BGR, pero los hex_to_rgb son RGB
            # Necesitamos convertir a RGB si los colores en COLOR_TO_CLASS_ID son RGB
            # Y la máscara de cv2.imread(..., cv2.IMREAD_COLOR) es BGR
            b, g, r = pixel_color
            rgb_pixel_color = (r, g, b)

            class_id = COLOR_TO_CLASS_ID.get(rgb_pixel_color, 0) # 0 para background si no se encuentra
            segmented_mask[y, x] = class_id
            
    return img, segmented_mask


def augment(img, msk):
    # flips
    if random.random() < 0.5:
        img = cv2.flip(img, 1); msk = cv2.flip(msk, 1)
    if random.random() < 0.2:
        img = cv2.flip(img, 0); msk = cv2.flip(msk, 0)
    # rot 90
    if AUG_ROTATE and random.random() < 0.5:
        k = random.choice([1, 2, 3])
        img = np.rot90(img, k).copy()
        msk = np.rot90(msk, k).copy()
    return img, msk

def preprocess(img, msk):
    img = cv2.resize(img, INPUT_SIZE, interpolation=cv2.INTER_LINEAR)
    msk = cv2.resize(msk, INPUT_SIZE, interpolation=cv2.INTER_NEAREST)
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32)/255.0
    msk = msk.astype(np.int32)
    return img, msk

def gen(data_pairs, training=True):
    while True:
        random.shuffle(data_pairs)
        for i in range(0, len(data_pairs), BATCH):
            batch_pairs = data_pairs[i:i+BATCH]
            imgs, msks = [], []
            for img_path, msk_path in batch_pairs: # Iterar sobre los pares de rutas
                img, msk = load_pair(img_path, msk_path)
                if training: img, msk = augment(img, msk)
                img, msk = preprocess(img, msk)
                imgs.append(img); msks.append(msk)
            x = np.stack(imgs, 0)                # (B,H,W,3)
            y = np.stack(msks, 0)                # (B,H,W)
            yield x, y

# ===== Model (U-Net simple) =====
def conv_block(x, f):
    x = tf.keras.layers.Conv2D(f, 3, padding="same", activation="relu")(x)
    x = tf.keras.layers.BatchNormalization()(x)
    x = tf.keras.layers.Conv2D(f, 3, padding="same", activation="relu")(x)
    x = tf.keras.layers.BatchNormalization()(x)
    return x

def build_unet(input_shape=(512,512,3), num_classes=NUM_CLASSES):
    inputs = tf.keras.Input(shape=input_shape)
    c1 = conv_block(inputs, 64);     p1 = tf.keras.layers.MaxPool2D()(c1)
    c2 = conv_block(p1, 128);        p2 = tf.keras.layers.MaxPool2D()(c2)
    c3 = conv_block(p2, 256);        p3 = tf.keras.layers.MaxPool2D()(c3)
    c4 = conv_block(p3, 512);        p4 = tf.keras.layers.MaxPool2D()(c4)
    bn = conv_block(p4, 1024)

    u4 = tf.keras.layers.UpSampling2D()(bn);  u4 = tf.keras.layers.Concatenate()([u4, c4]);  c5 = conv_block(u4, 512)
    u3 = tf.keras.layers.UpSampling2D()(c5);  u3 = tf.keras.layers.Concatenate()([u3, c3]);  c6 = conv_block(u3, 256)
    u2 = tf.keras.layers.UpSampling2D()(c6);  u2 = tf.keras.layers.Concatenate()([u2, c2]);  c7 = conv_block(u2, 128)
    u1 = tf.keras.layers.UpSampling2D()(c7);  u1 = tf.keras.layers.Concatenate()([u1, c1]);  c8 = conv_block(u1, 64)

    logits = tf.keras.layers.Conv2D(num_classes, 1, activation=None, name="logits")(c8)
    model = tf.keras.Model(inputs, logits, name="unet_planseg")
    return model

# ===== Loss & Metrics =====
def mIoU(num_classes=NUM_CLASSES):
    miou = tf.keras.metrics.MeanIoU(num_classes=num_classes)
    def update(y_true, y_pred):
        y_pred = tf.argmax(y_pred, axis=-1)
        miou.update_state(tf.cast(y_true, tf.int32), tf.cast(y_pred, tf.int32)) # Asegurar tipos
        return miou.result()
    return update

def train():
    train_data_pairs = read_id_list(SPLIT_DIR/"train.txt")
    val_data_pairs   = read_id_list(SPLIT_DIR/"val.txt")

    steps = math.ceil(len(train_data_pairs)/BATCH)
    vsteps = math.ceil(len(val_data_pairs)/BATCH)

    model = build_unet(input_shape=(*INPUT_SIZE,3))
    loss  = tf.keras.losses.SparseCategoricalCrossentropy(from_logits=True)
    opt   = tf.keras.optimizers.Adam(LR)

    model.compile(optimizer=opt, loss=loss, metrics=[mIoU()])

    # Asegúrate de que la carpeta de checkpoints exista
    os.makedirs("checkpoints", exist_ok=True)
    ckpt = tf.keras.callbacks.ModelCheckpoint("checkpoints/best.h5",
                                              monitor="val_loss", save_best_only=True, save_weights_only=True)
    

    print(f"Número de clases: {NUM_CLASSES}")
    print(f"Clases y sus IDs: {CLASSES}")

    model.fit(gen(train_data_pairs, True),
              validation_data=gen(val_data_pairs, False),
              steps_per_epoch=steps, validation_steps=vsteps,
              epochs=EPOCHS, workers=2, use_multiprocessing=False, verbose=1,
              callbacks=[ckpt])

    # carga el mejor y exporta SavedModel compatible con tu backend
    model.load_weights("checkpoints/best.h5")

    # Exportación "serving" que devuelve logits (B,H,W,K)
    @tf.function(input_signature=[tf.TensorSpec([None, *INPUT_SIZE, 3], tf.float32, name="image")])
    def serving_fn(x):
        return {"logits": model(x, training=False)}
    tf.saved_model.save(model, OUT_DIR, signatures={"serving_default": serving_fn})
    print(f"SavedModel exportado en: {OUT_DIR}")

if __name__ == "__main__":
    train()