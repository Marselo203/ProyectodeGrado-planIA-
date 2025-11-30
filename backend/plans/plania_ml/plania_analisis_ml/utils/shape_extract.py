#backend/plans/plania_ml/plania_analisis_ml/utils/shape_extract.py
import cv2
import numpy as np

def extract_polygon_coords(image_path: str, simplify_factor: float = 0.02):
    """
    Devuelve una lista de vértices [(x,y), ...] del polígono principal detectado.
    No muestra nada; es para uso de backend.
    """
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"No se pudo leer la imagen: {image_path}")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # binarización (invertida + OTSU)
    _, thresh = cv2.threshold(gray, 127, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError("No se detectaron contornos en la imagen de distribución.")

    contour = max(contours, key=cv2.contourArea)
    epsilon = simplify_factor * cv2.arcLength(contour, True)
    approx = cv2.approxPolyDP(contour, epsilon, True)

    coords = [(int(p[0][0]), int(p[0][1])) for p in approx]
    return coords
