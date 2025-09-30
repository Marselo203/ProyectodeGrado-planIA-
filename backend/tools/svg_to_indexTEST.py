import cairosvg
from lxml import etree
import numpy as np
import cv2
import os
import random

# Mapeo de las clases a colores (RGB) - Agregar colores específicos
LABELS_TO_CLASSES = {
    'wall': [0, 255, 0],         # Pared: verde
    'wall external': [0, 128, 0], # Pared externa: verde oscuro
    'door': [139, 69, 19],       # Puerta: café
    'glass': [135, 206, 235],    # Ventana: celeste
    'steps': [255, 255, 0],      # Escalera: amarillo
    'window': [135, 206, 235],   # Ventanas: celeste
    'alcove': [255, 0, 255],     # Alcove: magenta
    'kitchen': [255, 165, 0],    # Cocina: naranja
    'bath': [0, 0, 255],         # Baño: azul
    'furniture': [255, 0, 0],    # Mobiliario: rojo
    'column': [160, 82, 45],     # Columna: marrón
    'stairs': [255, 215, 0],     # Escalera: dorado
    'default': [169, 169, 169]   # Color por defecto: gris
}

def hex_to_rgb(hex_color):
    """Convierte un valor hexadecimal de color en una lista RGB."""
    try:
        hex_color = hex_color.strip('#')
        return [int(hex_color[i:i+2], 16) for i in (0, 2, 4)]
    except Exception as e:
        print(f"Error al convertir el color hexadecimal {hex_color} a RGB: {e}")
        return [0, 0, 0]

def generate_random_color():
    """Genera un color RGB aleatorio."""
    return [random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)]

def generate_contrast_color(rgb_color):
    """Genera un color que sea contrastante con el color dado"""
    # Calculamos el color complementario, una forma simple de hacerlo es invertir el color
    return [255 - c for c in rgb_color]

def convert_fill_to_mask(img, fill_color):
    """Convierte el color de relleno a una máscara de índice, basado en blanco/negro."""
    try:
        rgb = hex_to_rgb(fill_color)
        grayscale_value = int(np.mean(rgb))  # Convertir a gris (promedio de R, G, B)
        _, temp_mask = cv2.threshold(img, grayscale_value, 255, cv2.THRESH_BINARY)
        return temp_mask
    except Exception as e:
        print(f"Error al crear máscara para el color {fill_color}: {e}")
        return np.zeros(img.shape[:2], dtype=np.uint8)

def convert_stroke_to_mask(img, stroke_color):
    """Convierte el color de stroke a una máscara de índice, basada en los bordes."""
    try:
        rgb = hex_to_rgb(stroke_color)
        grayscale_value = int(np.mean(rgb))  # Convertir a gris (promedio de R, G, B)
        _, temp_mask = cv2.threshold(img, grayscale_value, 255, cv2.THRESH_BINARY)
        return temp_mask
    except Exception as e:
        print(f"Error al crear máscara para el color {stroke_color}: {e}")
        return np.zeros(img.shape[:2], dtype=np.uint8)

def preprocess_image(img):
    """Realiza un preprocesamiento para mejorar el contraste y reducir el ruido."""
    img = cv2.GaussianBlur(img, (5, 5), 0)  # Eliminar ruido
    img = cv2.equalizeHist(img)  # Aumentar el contraste
    return img

def svg_to_mask(svg_file_path, output_mask_path):
    try:
        print(f"Convirtiendo SVG a PNG: {svg_file_path}")
        # Convierte el SVG a PNG
        cairosvg.svg2png(url=svg_file_path, write_to='temp.png')

        if not os.path.exists('temp.png'):
            print("Error: no se generó el archivo PNG temporal.")
            return

        img = cv2.imread('temp.png', cv2.IMREAD_GRAYSCALE)  # Cargar en escala de grises
        if img is None:
            print(f"Error al cargar la imagen convertida.")
            return

        # Preprocesar la imagen
        img = preprocess_image(img)

        # Crear la máscara con fondo transparente (3 canales: RGB)
        mask = np.zeros((img.shape[0], img.shape[1], 3), dtype=np.uint8)

        # Contador de clases
        class_counter = {}

        tree = etree.parse(svg_file_path)
        root = tree.getroot()

        for element in root.iter():
            class_name = element.get("class")
            id_name = element.get("id")
            
            # Filtrar clases None y solo procesar clases válidas mapeadas
            if class_name is None and id_name is None:
                print("Clase 'None' y 'ID' encontrados, ignorando.")
                continue

            # Si la clase está vacía, intentamos usar el ID si está presente
            if class_name is None:
                class_name = id_name
            
            # Imprimir las clases y los IDs encontrados
            print(f"Clase encontrada en SVG: {class_name}, ID encontrado: {id_name}")

            # Asignar color basado en el mapeo de clases
            color = LABELS_TO_CLASSES.get(class_name.lower(), LABELS_TO_CLASSES['default'])

            # Si la clase o el ID no están en el mapeo, generamos un color aleatorio
            if class_name.lower() not in LABELS_TO_CLASSES:
                print(f"Clase no mapeada, asignando color aleatorio para {class_name}.")
                color = generate_random_color()

            # Si el stroke está presente, generar un color contrastante para él
            stroke_color = element.get("stroke")
            if stroke_color and stroke_color != 'none':
                stroke_color = generate_contrast_color(color)
                print(f"Generando color contrastante para stroke: {stroke_color}")
            else:
                stroke_color = color  # Si no tiene stroke, usar el mismo color

            # Contar las clases
            if class_name.lower() not in class_counter:
                class_counter[class_name.lower()] = 1
            else:
                class_counter[class_name.lower()] += 1

            # Obtener valores de 'fill' y 'stroke'
            fill = element.get("fill")

            # Procesar 'fill'
            if fill and fill != 'none':
                print(f"Procesando fill: {fill}")
                temp_mask = convert_fill_to_mask(img, fill)
                mask[temp_mask > 0] = color  # Asignar el color correspondiente

            # Procesar 'stroke'
            if stroke_color:
                print(f"Procesando stroke: {stroke_color}")
                temp_mask = convert_stroke_to_mask(img, stroke_color)
                mask[temp_mask > 0] = stroke_color  # Asignar el color correspondiente

        # Mostrar el conteo de clases
        print("Conteo de clases detectadas:")
        for class_name, count in class_counter.items():
            print(f"{class_name}: {count}")

        # Guardar la máscara generada para depuración
        cv2.imwrite('mask_debug.png', mask)
        print(f"Máscara guardada como 'mask_debug.png'.")

        # Guardar la máscara final
        print(f"Guardando la máscara final en {output_mask_path}")
        cv2.imwrite(output_mask_path, mask)
        print(f"Máscara guardada con éxito en {output_mask_path}")

        # Elimina la imagen temporal
        os.remove('temp.png')

    except Exception as e:
        print(f"Error al procesar el SVG: {e}")

# Ruta del archivo SVG y archivo de salida para la máscara
svg_file = 'cubicasa5k/cubicasa5k/high_quality/19/model.svg'  # Cambiar con la ruta de tu archivo SVG
output_mask = 'data/planseg/masks/mask.png'  # Cambiar con la ruta de salida

svg_to_mask(svg_file, output_mask)
