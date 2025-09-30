import cairosvg
from lxml import etree
import os
import cv2
import numpy as np
from PIL import Image
from pathlib import Path
import random # Asegúrate de que random esté importado si lo usas en process_data para shuffle

# =========================================================================
# Definiciones de CLASES y Colores RGB UNIFICADAS
# = Los valores numéricos de las clases (0-8)
# - Los colores RGB que USAMOS EN EL SVG (para que cairosvg los renderice)
# - El mapeo de esos colores RGB a los valores numéricos de clase
# =========================================================================

CLASSES = ["background", "wall", "door", "window", "furniture", "stairs", "column", "railing"]
NUM_CLASSES = len(CLASSES)

# Diccionario de CLASE -> VALOR NUMÉRICO -> COLOR RGB para el SVG
# Centralizamos aquí para evitar inconsistencias
CLASS_DEFINITIONS = {
    "background": {"value": 0, "svg_rgb": (0, 0, 0)},       # Negro
    "wall":       {"value": 1, "svg_rgb": (255, 0, 0)},     # Rojo
    "door":       {"value": 2, "svg_rgb": (255, 132, 245)}, # Rosa claro
    "window":     {"value": 3, "svg_rgb": (135, 206, 235)}, # Azul cielo
    "furniture":  {"value": 4, "svg_rgb": (210, 105, 30)},  # Café claro (antes chocolate)
    "stairs":     {"value": 5, "svg_rgb": (0, 128, 0)},     # Verde
    "column":   {"value": 6, "svg_rgb": (0, 0, 255)},     # Azul (anteriormente bath) - reasignado
    "railing":      {"value": 7, "svg_rgb": (255, 165, 0)},   # Naranja
     # Rosa (anteriormente patio) - reasignado
}

# Mapeo inverso de RGB usados en SVG a los valores numéricos de clase
COLOR_MAP_SVG_TO_CLASS_VALUE = {
    class_def["svg_rgb"]: class_def["value"]
    for class_name, class_def in CLASS_DEFINITIONS.items()
}

# =========================================================================
# Funciones auxiliares para obtener colores RGB del SVG
# =========================================================================

def get_svg_fill_color_for_element(element_id, element_class):
    """
    Determina el color RGB para el atributo 'fill' de un elemento SVG
    basándose en su ID y clase.
    """
    # Prioridad alta para IDs específicos
    if "Wall" in element_id:
        return CLASS_DEFINITIONS["wall"]["svg_rgb"]
    elif "Door" in element_id:
        return CLASS_DEFINITIONS["door"]["svg_rgb"]
    elif "Panel" in element_id:
        return CLASS_DEFINITIONS["door"]["svg_rgb"] # Asumimos Panel es como Door
    elif "Window" in element_id:
        return CLASS_DEFINITIONS["window"]["svg_rgb"]
    elif "Column" in element_id:
        return CLASS_DEFINITIONS["furniture"]["svg_rgb"] # Mapeado a furniture
    elif "Furniture" in element_id:
        return CLASS_DEFINITIONS["furniture"]["svg_rgb"]
    elif "Stairs" in element_id:
        return CLASS_DEFINITIONS["stairs"]["svg_rgb"]
    elif "Railing" in element_id:
        return CLASS_DEFINITIONS["table"]["svg_rgb"] # Mapeado a table (ajusta si Railing es otra clase)

    # Prioridad media para clases de "Space"
    if element_class and "Space" in element_class:
        lower_class = element_class.lower()
        if "bath" in lower_class:
            return CLASS_DEFINITIONS["elevator"]["svg_rgb"] # Mapeado a elevator
        elif "bedroom" in lower_class:
            return CLASS_DEFINITIONS["chair"]["svg_rgb"] # Mapeado a chair
        elif "room" in lower_class:
            return CLASS_DEFINITIONS["background"]["svg_rgb"] # Mapeado a background
        elif "kitchen" in lower_class:
            return CLASS_DEFINITIONS["background"]["svg_rgb"]
        elif "dining" in lower_class:
            return CLASS_DEFINITIONS["background"]["svg_rgb"]
        elif "outdoor" in lower_class:
            return CLASS_DEFINITIONS["background"]["svg_rgb"]
        elif "patio" in lower_class:
            return CLASS_DEFINITIONS["background"]["svg_rgb"]
        elif "elevated" in lower_class:
            return CLASS_DEFINITIONS["background"]["svg_rgb"]

    # Por defecto, si no coincide con nada, es fondo
    return CLASS_DEFINITIONS["background"]["svg_rgb"]

# =========================================================================
# Función principal de generación de máscaras
# =========================================================================

def generate_mask_with_numeric_values(svg_file_path, output_png_path):
    tree = etree.parse(svg_file_path)
    root = tree.getroot()

    # Procesar el SVG y cambiar el color de los elementos con 'fill'
    for element in root.iter():
        style = element.attrib.get('style')
        element_class = element.attrib.get('class')
        element_id = element.attrib.get('id')
        
        # Eliminar display: none para Floor si existe
        if style and 'display: none;' in style and element_class == 'Floor':
            print(f"DEBUG: Elemento con clase 'Floor' y ID {element.attrib.get('id')} tiene 'display: none;', eliminando el atributo.")
            element.attrib['style'] = style.replace('display: none;', '')

        svg_rgb_tuple = get_svg_fill_color_for_element(element_id, element_class)
        
        # Convertir la tupla RGB a cadena para el atributo 'fill' del SVG
        svg_color_string = f"rgb({svg_rgb_tuple[0]}, {svg_rgb_tuple[1]}, {svg_rgb_tuple[2]})"
        
        # Asignar el color al elemento SVG
        element.attrib['fill'] = svg_color_string
        element.attrib['stroke'] = 'none' # Asegurarse de que no haya bordes que interfieran
        # print(f"DEBUG: Elemento ID: {element_id}, Class: {element_class}, Fill: {svg_color_string}")


    # Guardar el SVG modificado temporalmente
    modified_svg_path = 'modified_temp.svg'
    tree.write(modified_svg_path)

    # Convertir el SVG modificado a PNG para procesarlo
    temp_png_path = 'temp_mask_cairosvg.png'
    try:
        cairosvg.svg2png(url=modified_svg_path, write_to=temp_png_path, scale=1.0) # Asegura escala 1.0 para evitar cambios de tamaño
    except Exception as e:
        print(f"ERROR: Error al convertir el SVG a PNG con cairosvg: {e}")
        return

    # Post-procesar el PNG para asignar los valores numéricos de clase
    try:
        mask_img_rgb = Image.open(temp_png_path).convert("RGB")
        mask_data_array = np.array(mask_img_rgb) # Convertir a array NumPy para procesamiento

        # Crea una máscara de salida vacía con el tipo de datos correcto (uint8 para 0-255)
        final_mask = np.zeros(mask_data_array.shape[:2], dtype=np.uint8)

        # Mapea cada color RGB en la imagen a su valor numérico de clase
        # Iterar sobre las claves (tuplas RGB) en COLOR_MAP_SVG_TO_CLASS_VALUE
        for rgb_key, class_value in COLOR_MAP_SVG_TO_CLASS_VALUE.items():
            # Crear un array booleano donde True indica que los píxeles coinciden con rgb_key
            # Usamos list(rgb_key) para asegurar que np.all compare correctamente
            match_pixels = np.all(mask_data_array == list(rgb_key), axis=-1)
            
            # Asignar el class_value a todos los píxeles que coinciden
            final_mask[match_pixels] = class_value
            # print(f"DEBUG: Mapeando RGB {rgb_key} a clase {class_value}. Píxeles encontrados: {np.sum(match_pixels)}")
        
        # Guardar la máscara final con valores numéricos
        cv2.imwrite(output_png_path, final_mask)
        print(f"INFO: Máscara numérica guardada en: {output_png_path}")

    except Exception as e:
        print(f"ERROR: Error durante el post-procesado del PNG para la máscara numérica: {e}")
    finally:
        # Limpiar archivos temporales
        if os.path.exists(modified_svg_path):
            os.remove(modified_svg_path)
        if os.path.exists(temp_png_path):
            os.remove(temp_png_path)

# =========================================================================
# Función para procesar todos los datos (sin cambios significativos aquí)
# =========================================================================
def process_data(input_dir, output_images_dir, output_masks_dir, splits_dir):
    os.makedirs(output_images_dir, exist_ok=True)
    os.makedirs(output_masks_dir, exist_ok=True)
    os.makedirs(splits_dir, exist_ok=True)

    images_list = []
    
    with open(os.path.join(splits_dir, "train.txt"), 'w') as f: pass
    with open(os.path.join(splits_dir, "val.txt"), 'w') as f: pass

    # Aseguramos que input_dir sea un Path object para usar relative_to más abajo
    input_dir_path = Path(input_dir)

    for root_dir, _, files in os.walk(input_dir):
        for file_name in files:
            if file_name.endswith("_original.png"):
                
                relative_image_path = Path(root_dir) / file_name
                # Asegúrate de que el path a relative_to sea el input_dir_path
                relative_image_path = relative_image_path.relative_to(input_dir_path)
                
                original_image_full_path = Path(root_dir) / file_name

                svg_file_path = Path(root_dir) / "model.svg"
                
                building_id = Path(root_dir).name 
                mask_output_file_name = f"{building_id}_{file_name.replace('.png', '_mask.png')}"
                mask_output_full_path = output_masks_dir / mask_output_file_name

                if not svg_file_path.exists():
                    print(f"ADVERTENCIA: No se encontró model.svg en {root_dir}. Saltando máscara para {file_name}")
                    continue

                generate_mask_with_numeric_values(str(svg_file_path), str(mask_output_full_path))

                destination_image_path = output_images_dir / relative_image_path
                os.makedirs(destination_image_path.parent, exist_ok=True)
                if not destination_image_path.exists():
                    import shutil
                    shutil.copy(original_image_full_path, destination_image_path)
                    print(f"INFO: Copiada imagen: {original_image_full_path} a {destination_image_path}")

                images_list.append(str(relative_image_path))

    random.shuffle(images_list)
    train_split_idx = int(0.8 * len(images_list))
    train_images = images_list[:train_split_idx]
    val_images = images_list[train_split_idx:]

    with open(os.path.join(splits_dir, "train.txt"), 'w') as f_train:
        for image_id in train_images:
            f_train.write(image_id + '\n')
    with open(os.path.join(splits_dir, "val.txt"), 'w') as f_val:
        for image_id in val_images:
            f_val.write(image_id + '\n')
    
    print(f"INFO: Generados {len(train_images)} IDs de entrenamiento y {len(val_images)} IDs de validación.")


# =========================================================================
# Ejecución principal
# =========================================================================

# Directorios de entrada/salida
# ¡IMPORTANTE! Asegúrate de que input_dir sea el padre de las carpetas como '11140'
# donde se encuentran los SVG y las PNG originales.
# Si tu estructura es 'cubicasa5k/cubicasa5k/high_quality_architectural/11140/...',
# entonces input_dir debería ser 'cubicasa5k/cubicasa5k/high_quality_architectural'.
# Parece que tu línea 'input_dir = 'data/planseg/images/cubicasa5k/cubicasa5k/colorful''
# es incorrecta. Debería apuntar a la base de tus datos RAW.

input_dir = 'cubicasa5k/colorful' # Ajusta esto a la ruta REAL de tus SVGs originales y PNGs
output_images_dir = Path('data/planseg/images')
output_masks_dir = Path('data/planseg/masks2')
splits_dir = Path('data/planseg/splits')

# Procesar los datos y generar las imágenes y máscaras
process_data(input_dir, output_images_dir, output_masks_dir, splits_dir)