import cairosvg
from lxml import etree
import numpy as np
import cv2
import os

# Mapeo de las clases a colores
LABELS_TO_CLASSES = {
    'wall': 1,         # Pared
    'door': 2,         # Puerta
    'glass': 3,        # Ventana
    'steps': 4,        # Escalera
    'furniture': 5,    # Mobiliario
    'window': 6,       # Ventanas
    # Agrega más etiquetas si es necesario
}

def hex_to_rgb(hex_color):
    """Convierte un valor hexadecimal de color en una lista RGB."""
    hex_color = hex_color.strip('#')
    return [int(hex_color[i:i+2], 16) for i in (0, 2, 4)]

def convert_fill_to_mask(hsv_img, fill_color):
    """Convierte el color fill a una máscara de índice."""
    # Convertir el color de hexadecimal a HSV
    rgb = hex_to_rgb(fill_color)
    hsv_color = cv2.cvtColor(np.uint8([[rgb]]), cv2.COLOR_RGB2HSV)[0][0]
    
    # Definir el rango de colores en el espacio HSV
    lower_hsv = np.array([hsv_color[0] - 10, 50, 50], dtype=np.uint8)
    upper_hsv = np.array([hsv_color[0] + 10, 255, 255], dtype=np.uint8)
    
    # Crear la máscara
    temp_mask = cv2.inRange(hsv_img, lower_hsv, upper_hsv)
    return temp_mask

def svg_to_mask(svg_file_path, output_mask_path):
    # Convierte el SVG a PNG
    cairosvg.svg2png(url=svg_file_path, write_to='temp.png')

    # Cargar la imagen generada
    img = cv2.imread('temp.png')

    # Procesar la imagen para obtener las máscaras en espacio HSV
    hsv_img = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask = np.zeros(hsv_img.shape[:2], dtype=np.uint8)

    tree = etree.parse(svg_file_path)
    root = tree.getroot()

    # Recorremos los elementos del SVG
    for element in root.iter():
        class_name = element.get("class")
        if class_name and class_name in LABELS_TO_CLASSES:
            # Define el valor correspondiente para la clase
            color = LABELS_TO_CLASSES[class_name]

            # Verifica los valores de color en el atributo 'fill' y 'stroke'
            fill = element.get("fill")
            stroke = element.get("stroke")

            # Procesa la máscara por fill si existe
            if fill:
                temp_mask = convert_fill_to_mask(hsv_img, fill)
                mask[temp_mask > 0] = color  # Asigna la clase correspondiente al color

            # Si también deseas usar stroke, puedes agregar esta lógica
            if stroke:
                # Repetimos el mismo proceso para stroke, si se desea
                temp_mask = convert_fill_to_mask(hsv_img, stroke)
                mask[temp_mask > 0] = color  # Asignamos la clase correspondiente al color

    # Guardar la máscara resultante
    cv2.imwrite(output_mask_path, mask)

    # Elimina la imagen temporal
    os.remove('temp.png')


# Ruta al archivo SVG y al archivo de salida de la máscara
svg_file = 'cubicasa5k/cubicasa5k/high_quality_architectural/1/model.svg'  # Cambia esto con tu ruta
output_mask = 'data/planseg/masks/mask.png'  # Cambia esto con la ruta de salida

svg_to_mask(svg_file, output_mask)
