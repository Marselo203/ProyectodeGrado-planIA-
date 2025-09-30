import cairosvg
from lxml import etree
import random
import os
from pathlib import Path

def generate_mask_with_random_colors(svg_file_path, output_png_path):
    # Leer el archivo SVG
    tree = etree.parse(svg_file_path)
    root = tree.getroot()

    # Asignación de colores según el ID o palabra clave en el ID
    def get_color_by_id(element_id):
        if "Wall" in element_id:
            return '#FF0000'  # Rojo puro (asegura consistencia para el modelo)
        elif "Door" in element_id or "Panel" in element_id:
            return '#00FF00' # Verde para Door/Panel
        elif "Window" in element_id:
            return '#0000FF'  # Azul para Window
        elif "Column" in element_id:
            return '#800000'  # Rojo oscuro para Column
        elif "Furniture" in element_id:
            return '#A52A2A'  # Marrón para Furniture
        elif "Stairs" in element_id:
            return '#FFFF00'  # Amarillo para Stairs
        elif "Railing" in element_id:
            return '#FFA500'  # Naranja para Railing
        return None  # Si no coincide, no cambia color

    # Colores para las clases 'Space'
    # Es crucial que estos colores sean únicos y distintos de los de 'get_color_by_id'
    # para que el modelo pueda distinguirlos.
    def get_space_color(element_class):
        if "bath" in element_class.lower():
            return '#00FFFF'  # Cyan para Bath
        elif "bedroom" in element_class.lower():
            return '#FF00FF'  # Magenta para Bedroom
        elif "room" in element_class.lower() and "bed" not in element_class.lower() and "bath" not in element_class.lower() and "dining" not in element_class.lower():
            return '#008000'  # Verde oscuro para Room (general)
        elif "kitchen" in element_class.lower():
            return '#800080'  # Púrpura para Kitchen
        elif "dining" in element_class.lower():
            return '#FFC0CB'  # Rosa para Dining
        elif "outdoor" in element_class.lower():
            return '#ADD8E6'  # Azul claro para Outdoor
        elif "patio" in element_class.lower():
            return '#DDA0DD'  # Ciruela para Patio
        elif "elevated" in element_class.lower():
            return '#4682B4'  # Azul acero para Elevated
        return None  # Si no coincide, no cambia color

    # Procesar el SVG y cambiar el color de los elementos con 'fill'
    for element in root.iter():
        style = element.attrib.get('style')
        element_class = element.attrib.get('class')
        element_id = element.attrib.get('id')

        # Si el elemento es un Floor y tiene 'display: none;', lo quitamos
        if style and 'display: none;' in style and element_class == 'Floor':
            print(f"Elemento con clase 'Floor' y ID {element.attrib.get('id')} tiene 'display: none;', eliminando el atributo.")
            element.attrib['style'] = style.replace('display: none;', '')

        # Priorizar ID para elementos específicos
        if element_id:
            color = get_color_by_id(element_id)
            if color:
                # print(f"Elemento con ID {element_id} encontrado, cambiando su color a {color}.")
                element.attrib['fill'] = color
                continue # Ya se asignó color por ID, pasar al siguiente

        # Luego, si no se asignó por ID, intentar por clase específica (Walls, Doors, etc.)
        if element_class: # Este bloque es para clases como "Wall", "Door", etc. si no tienen ID específico
            color = get_color_by_id(element_class) # Usamos la misma función para consistencia
            if color:
                # print(f"Elemento con clase {element_class} encontrado, cambiando su color a {color}.")
                element.attrib['fill'] = color
                continue # Ya se asignó color por clase, pasar al siguiente

        # Finalmente, para los "Space"
        if element_class and "Space" in element_class:
            color = get_space_color(element_class)
            if color:
                # print(f"Elemento con clase {element_class} (Space) encontrado, cambiando su color a {color}.")
                element.attrib['fill'] = color
                continue

    # Guardar el SVG modificado antes de convertirlo a PNG
    modified_svg_path = 'modified_temp.svg'
    tree.write(modified_svg_path)

    # Convertir el SVG modificado a PNG para procesarlo
    try:
        cairosvg.svg2png(url=modified_svg_path, write_to=output_png_path)
    except Exception as e:
        print(f"Error al convertir el SVG a PNG: {e}")
        return

def process_data(input_dir, output_images_dir, output_masks_dir, splits_dir):
    # Crear las carpetas de imágenes y máscaras si no existen
    os.makedirs(output_images_dir, exist_ok=True)
    os.makedirs(output_masks_dir, exist_ok=True)
    os.makedirs(splits_dir, exist_ok=True) # Asegúrate de crear la carpeta splits

    # Lista para almacenar tuplas de (ruta_imagen, ruta_mascara)
    data_pairs = []

    # Recorrer la carpeta 'colorful' y generar máscaras
    for folder_name in os.listdir(input_dir):
        folder_path = os.path.join(input_dir, folder_name)
        
        if os.path.isdir(folder_path):
            for file_name in os.listdir(folder_path):
                if file_name.endswith("_original.png"):
                    original_image_full_path = Path(os.path.join(folder_path, file_name))
                    
                    # Definir la ruta de destino de la imagen en 'data/planseg/images'
                    # Queremos que la estructura sea plana en 'data/planseg/images',
                    # con nombres únicos como 'BUILDINGID_FILENAME.png'
                    output_image_name = f"{folder_name}_{file_name}"
                    output_image_path = Path(output_images_dir) / output_image_name
                    
                    # Copiar la imagen original a la carpeta de salida
                    # ¡Importante! Asegúrate de que las imágenes se muevan o copien
                    # a la ubicación que usará el U-Net.
                    # Por ahora, solo copiamos la ruta, pero si IMG_DIR apunta a `output_images_dir`,
                    # necesitas asegurarte de que los archivos estén allí.
                    # Para este ejemplo, asumiré que las rutas en train.txt/val.txt serán a 'output_images_dir'
                    # y no a la carpeta original 'cubicasa5k/colorful'.
                    
                    # Simplemente movemos o copiamos el archivo:
                    # shutil.copy(original_image_full_path, output_image_path)
                    # O si ya están en el lugar correcto, solo usamos la ruta.
                    # Aquí vamos a asumir que necesitas copiarlo:
                    try:
                        os.link(original_image_full_path, output_image_path) # Usar link duro para eficiencia
                    except FileExistsError:
                        pass # Si ya existe, no hacer nada

                    # Crear la máscara correspondiente usando el archivo SVG
                    svg_file_path = os.path.join(folder_path, "model.svg")
                    mask_name = f"{folder_name}_{file_name.replace('.png', '_mask.png')}"
                    mask_path = Path(output_masks_dir) / mask_name
                    
                    generate_mask_with_random_colors(svg_file_path, str(mask_path))

                    # Guardar la tupla (ruta_imagen_salida, ruta_mascara_salida)
                    data_pairs.append((str(output_image_path), str(mask_path)))

    # Mezclar los pares para asegurar una división aleatoria
    random.shuffle(data_pairs)

    # Dividir los datos en entrenamiento y validación (por ejemplo, 80% entrenamiento, 20% validación)
    split_idx = int(0.8 * len(data_pairs))
    train_data = data_pairs[:split_idx]
    val_data = data_pairs[split_idx:]

    # Guardar las particiones de entrenamiento y validación
    with open(os.path.join(splits_dir, "train.txt"), 'w') as f_train:
        for img_path, mask_path in train_data:
            f_train.write(f"{img_path},{mask_path}\n") # Guarda ambos en la misma línea, separados por coma

    with open(os.path.join(splits_dir, "val.txt"), 'w') as f_val:
        for img_path, mask_path in val_data:
            f_val.write(f"{img_path},{mask_path}\n") # Guarda ambos en la misma línea, separados por coma

    print(f"Procesamiento completo. {len(train_data)} pares para entrenamiento, {len(val_data)} para validación.")

# Directorios
input_dir = 'cubicasa5k/colorful'
output_images_dir = 'data/planseg/images'
output_masks_dir = 'data/planseg/masks'
splits_dir = 'data/planseg/splits'

# Procesar los datos y generar las imágenes y máscaras
process_data(input_dir, output_images_dir, output_masks_dir, splits_dir)