from lxml import etree
import numpy as np
import random

def polygons_to_svg(polygons, types, room_polygons, room_types, height, width, filename="output.svg"):
    """
    Convierte los polígonos de la predicción de un plano a un archivo SVG.

    Args:
        polygons (list): Lista de polígonos para paredes, ventanas, puertas, etc.
        types (list): Lista de diccionarios con el tipo y la clase de cada polígono.
        room_polygons (list): Lista de polígonos para las habitaciones.
        room_types (list): Lista de diccionarios con el tipo y la clase de cada habitación.
        height (int): Altura del plano.
        width (int): Ancho del plano.
        filename (str): Nombre del archivo SVG de salida.
    """

    # --- Clases y colores (personalizables) ---
    room_classes = {
        1: "Living Room", 2: "Kitchen", 3: "Bedroom",
        4: "Bathroom", 5: "Closet", 6: "Balcony",
        7: "Corridor", 8: "Dining Room", 9: "Undefined"
    }
    wall_class = "Wall"
    window_class = "Window"
    door_class = "Door"
    icon_classes = {
        1: "closet", 2: "toilet", 3: "washbasin",
        4: "range_hood", 5: "refrigerator", 6: "sink",
        7: "sofa", 8: "table", 9: "tv_stand", 10: "wardrobe"
    }

    def get_random_color():
        return f"#{random.randint(0, 0xFFFFFF):06x}"

    # --- Creación del SVG ---
    SVG_NAMESPACE = "http://www.w3.org/2000/svg"
    XLINK_NAMESPACE = "http://www.w3.org/1999/xlink"
    NSMAP = {None: SVG_NAMESPACE, "xlink": XLINK_NAMESPACE}

    root = etree.Element("svg", nsmap=NSMAP, height=str(height), version="1.1", width=str(width), id="temp",
                         viewBox=f"0 0 {width} {height}")
    etree.SubElement(root, "defs")
    model_group = etree.SubElement(root, "g", id="Model", attrib={"class": "Model v1-1"})
    floor_group = etree.SubElement(model_group, "g", attrib={"class": "Floor"})
    floorplan_group = etree.SubElement(floor_group, "g", id="Floor-1", attrib={"class": "Floorplan Floor-1"})

    # --- Dibuja las Habitaciones ---
    for i, room_poly in enumerate(room_polygons):
        room_class_id = room_types[i].get('class', 9)
        room_name = room_classes.get(room_class_id, "Undefined")
        points_str = " ".join([f"{p[0]},{p[1]}" for p in room_poly])

        space_group = etree.SubElement(floorplan_group, "g", id=f"space-{i}", fill="#ffffff", stroke="#ffffff",
                                       style="fill-opacity: 1; stroke-opacity: 1; stroke-width: 0.2;",
                                       attrib={"class": f"Space {room_name.replace(' ', '')}"})
        etree.SubElement(space_group, "polygon", points=points_str)

        # Añade etiquetas de dimensión (simplificado)
        centroid = np.mean(room_poly, axis=0)
        dimension_group = etree.SubElement(space_group, "g",
                                           transform=f"matrix(1,0,0,1,{room_poly[0][0]},{room_poly[0][1]})",
                                           attrib={"class": "Dimension"})
        label_group = etree.SubElement(dimension_group, "g",
                                       transform=f"matrix(1,0,0,1,{centroid[0] - room_poly[0][0]},{centroid[1] - room_poly[0][1]})",
                                       attrib={"class": "SpaceDimensionsLabel"})
        name_label_group = etree.SubElement(label_group, "g", id="NameLabel", style="display: block;",
                                            attrib={"class": "TextLabel NameLabel"})
        name_text = etree.SubElement(name_label_group, "text", x="0", y="0em", fill="#000000", stroke="none",
                                     style="font-family: Verdana; font-size: 12px; fill-opacity: 1; cursor: default;")
        name_text.text = room_name

    # --- Dibuja Paredes, Ventanas, Puertas e Iconos ---
    for i, poly in enumerate(polygons):
        poly_type_info = types[i]
        points_str = " ".join([f"{p[0]},{p[1]}" for p in poly])
        class_name = ""
        fill_color = "#000000"  # Por defecto para paredes
        stroke_color = "#000000"

        if poly_type_info['type'] == 'wall':
            class_name = wall_class
        elif poly_type_info['type'] == 'window':
            class_name = window_class
            fill_color = "#f0f0ff"
        elif poly_type_info['type'] == 'door':
            class_name = door_class
            fill_color = "#ffffff"
        elif poly_type_info['type'] == 'icon':
            icon_class_id = poly_type_info.get('class', 0)
            class_name = icon_classes.get(icon_class_id, "Icon")
            fill_color = get_random_color()


        element_group = etree.SubElement(floorplan_group, "g", id=f"{class_name.lower()}-{i}", fill=fill_color,
                                         stroke=stroke_color,
                                         style="fill-opacity: 1; stroke-opacity: 1; stroke-width: 0.2;",
                                         attrib={"class": class_name})
        etree.SubElement(element_group, "polygon", points=points_str)


    # --- Guarda el archivo SVG ---
    with open(filename, 'wb') as f:
        f.write(etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8"))

    print(f"SVG guardado como: {filename}")

# --- Ejemplo de Uso ---
# Simulación de datos de predicción para demostración
# En un caso real, usarías la salida de tu modelo:
# polygons, types, room_polygons, room_types = get_polygons(...)

# Simulación de polígonos y tipos
polygons = [
    np.array([[10, 10], [200, 10], [200, 20], [10, 20]]),  # Pared
    np.array([[50, 10], [100, 10], [100, 5], [50, 5]]),      # Ventana
    np.array([[150, 20], [160, 20], [160, 40], [150, 40]]),  # Puerta
]
types = [
    {'type': 'wall', 'class': 0},
    {'type': 'window', 'class': 1},
    {'type': 'door', 'class': 2}
]
room_polygons = [
    np.array([[20, 30], [180, 30], [180, 150], [20, 150]]), # Habitación
]
room_types = [
    {'type': 'room', 'class': 1} # Living Room
]
height = 200
width = 210

# Llamada a la función de exportación
polygons_to_svg(polygons, types, room_polygons, room_types, height, width, "plano_generado.svg")