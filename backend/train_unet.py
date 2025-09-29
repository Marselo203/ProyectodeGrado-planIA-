# train_unet.py
import os, math, random
import numpy as np
import tensorflow as tf
import cv2
from pathlib import Path

# ===== Config =====
CLASSES = ["background","wall","door","window","furniture","stairs","elevator","table","chair"]
NUM_CLASSES = len(CLASSES)
IMG_DIR = Path("data/planseg/images")
MSK_DIR = Path("data/planseg/masks")
SPLIT_DIR = Path("data/planseg/splits")
OUT_DIR = Path("models/segmodel")     # <- lo que tu backend carga
INPUT_SIZE = (512, 512)               # ajustable
BATCH = 4
EPOCHS = 50
LR = 1e-3
AUG_ROTATE = True

# ===== Data loader =====
def read_id_list(split_file):
    return [l.strip() for l in open(split_file, "r") if l.strip()]

def load_pair(idx):
    img = cv2.imread(str(IMG_DIR/f"{idx}.png"), cv2.IMREAD_COLOR)
    msk = cv2.imread(str(MSK_DIR/f"{idx}.png"), cv2.IMREAD_GRAYSCALE)
    if img is None or msk is None:
        raise FileNotFoundError(idx)
    return img, msk

def augment(img, msk):
    # flips
    if random.random() < 0.5:
        img = cv2.flip(img, 1); msk = cv2.flip(msk, 1)
    if random.random() < 0.2:
        img = cv2.flip(img, 0); msk = cv2.flip(msk, 0)
    # rot 90
    if AUG_ROTATE and random.random() < 0.5:
        k = random.choice([1,2,3])
        img = np.rot90(img, k).copy()
        msk = np.rot90(msk, k).copy()
    return img, msk

def preprocess(img, msk):
    img = cv2.resize(img, INPUT_SIZE, interpolation=cv2.INTER_LINEAR)
    msk = cv2.resize(msk, INPUT_SIZE, interpolation=cv2.INTER_NEAREST)
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32)/255.0
    msk = msk.astype(np.int32)
    return img, msk

def gen(ids, training=True):
    while True:
        random.shuffle(ids)
        for i in range(0, len(ids), BATCH):
            batch_ids = ids[i:i+BATCH]
            imgs, msks = [], []
            for idx in batch_ids:
                img, msk = load_pair(idx)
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
    # salida (B,H,W,K) sin softmax; usamos SparseCategoricalCrossentropy(from_logits=True)
    model = tf.keras.Model(inputs, logits, name="unet_planseg")
    return model

# ===== Loss & Metrics =====
def mIoU(num_classes=NUM_CLASSES):
    miou = tf.keras.metrics.MeanIoU(num_classes=num_classes)
    def update(y_true, y_pred):
        y_pred = tf.argmax(y_pred, axis=-1)
        miou.update_state(y_true, y_pred)
        return miou.result()
    return update

def train():
    train_ids = read_id_list(SPLIT_DIR/"train.txt")
    val_ids   = read_id_list(SPLIT_DIR/"val.txt")

    steps = math.ceil(len(train_ids)/BATCH)
    vsteps = math.ceil(len(val_ids)/BATCH)

    model = build_unet(input_shape=(*INPUT_SIZE,3))
    loss  = tf.keras.losses.SparseCategoricalCrossentropy(from_logits=True)
    opt   = tf.keras.optimizers.Adam(LR)

    model.compile(optimizer=opt, loss=loss, metrics=[mIoU()])

    ckpt = tf.keras.callbacks.ModelCheckpoint("checkpoints/best.h5",
                                              monitor="val_loss", save_best_only=True, save_weights_only=True)
    os.makedirs("checkpoints", exist_ok=True)

    model.fit(gen(train_ids, True),
              validation_data=gen(val_ids, False),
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
