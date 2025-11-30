# plania_analisis_ml/polygons_to_svg.py
import numpy as np
import svgwrite
from skimage import measure
import cv2

def create_polygon_svg(rooms_pred, icons_pred, output_path, simplify_tolerance=1.0):
    """
    Crear SVG con polígonos en lugar de píxeles individuales
    """
    height, width = rooms_pred.shape
    
    dwg = svgwrite.Drawing(output_path, size=(f'{width}px', f'{height}px'), profile='full')
    
    # Colores (mismos que antes)
    room_colors = {
        0: '#DCDCDC', 1: '#b3de69', 2: '#000000', 3: '#8dd3c7', 
        4: '#fdb462', 5: '#fccde5', 6: '#80b1d3', 7: '#808080', 
        8: '#fb8072', 9: '#696969', 10: '#577a4d', 11: '#ffffb3'
    }
    
    icon_colors = {
        0: '#DCDCDC', 1: '#8dd3c7', 2: '#b15928', 3: '#fdb462', 
        4: '#ffff99', 5: '#fccde5', 6: '#80b1d3', 7: '#808080', 
        8: '#fb8072', 9: '#696969', 10: '#577a4d'
    }
    
    # Fondo
    dwg.add(dwg.rect(insert=(0, 0), size=(f'{width}px', f'{height}px'), fill='white'))
    
    # Crear polígonos para rooms
    for room_class in range(1, 12):  # Ignorar background (0)
        mask = (rooms_pred == room_class).astype(np.uint8)
        
        if np.any(mask):
            # Encontrar contornos
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            
            for contour in contours:
                if len(contour) > 2:  # Necesitamos al menos 3 puntos para un polígono
                    # Simplificar contorno
                    epsilon = simplify_tolerance * cv2.arcLength(contour, True)
                    approx = cv2.approxPolyDP(contour, epsilon, True)
                    
                    # Convertir a formato SVG
                    points = [(float(point[0][0]), float(point[0][1])) for point in approx]
                    
                    if len(points) >= 3:
                        color = room_colors.get(room_class, '#FFFFFF')
                        dwg.add(dwg.polygon(
                            points=points,
                            fill=color,
                            fill_opacity=0.7,
                            stroke='none'
                        ))
    
    # Crear polígonos para icons
    for icon_class in range(1, 11):  # Ignorar "No Icon" (0)
        mask = (icons_pred == icon_class).astype(np.uint8)
        
        if np.any(mask):
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            
            for contour in contours:
                if len(contour) > 2:
                    epsilon = simplify_tolerance * cv2.arcLength(contour, True)
                    approx = cv2.approxPolyDP(contour, epsilon, True)
                    
                    points = [(float(point[0][0]), float(point[0][1])) for point in approx]
                    
                    if len(points) >= 3:
                        color = icon_colors.get(icon_class, '#FF0000')
                        dwg.add(dwg.polygon(
                            points=points,
                            fill=color,
                            fill_opacity=0.9,
                            stroke='black',
                            stroke_width=1
                        ))
    
    dwg.save()
    print(f"SVG con polígonos guardado en: {output_path}")

def create_detailed_svg(rooms_pred, icons_pred, output_path):
    """
    SVG detallado con información de clases
    """
    height, width = rooms_pred.shape
    
    dwg = svgwrite.Drawing(output_path, size=(f'{width}px', f'{height}px'), profile='full')
    
    # Definir estilos
    styles = """
    <style>
        .room { fill-opacity: 0.7; stroke: none; }
        .icon { fill-opacity: 0.9; stroke: black; stroke-width: 1; }
        .wall { fill-opacity: 0.9; }
        .text { font-family: Arial; font-size: 8px; fill: black; }
    </style>
    """
    dwg.defs.add(dwg.style(styles))
    
    # Colores
    room_colors = {
        0: '#DCDCDC', 1: '#b3de69', 2: '#000000', 3: '#8dd3c7', 
        4: '#fdb462', 5: '#fccde5', 6: '#80b1d3', 7: '#808080', 
        8: '#fb8072', 9: '#696969', 10: '#577a4d', 11: '#ffffb3'
    }
    
    icon_colors = {
        0: '#DCDCDC', 1: '#8dd3c7', 2: '#b15928', 3: '#fdb462', 
        4: '#ffff99', 5: '#fccde5', 6: '#80b1d3', 7: '#808080', 
        8: '#fb8072', 9: '#696969', 10: '#577a4d'
    }
    
    room_names = [
        "Background", "Outdoor", "Wall", "Kitchen", "Living Room", 
        "Bed Room", "Bath", "Entry", "Railing", "Storage", "Garage", "Undefined"
    ]
    
    icon_names = [
        "No Icon", "Window", "Door", "Closet", "Electrical Appliance",
        "Toilet", "Sink", "Sauna Bench", "Fire Place", "Bathtub", "Chimney"
    ]
    
    # Fondo
    dwg.add(dwg.rect(insert=(0, 0), size=(f'{width}px', f'{height}px'), fill='white'))
    
    # Dibujar rooms como polígonos
    for room_class in range(1, 12):
        mask = (rooms_pred == room_class).astype(np.uint8)
        
        if np.any(mask):
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            
            for contour in contours:
                if len(contour) > 2:
                    epsilon = 1.0 * cv2.arcLength(contour, True)
                    approx = cv2.approxPolyDP(contour, epsilon, True)
                    
                    points = [(float(point[0][0]), float(point[0][1])) for point in approx]
                    
                    if len(points) >= 3:
                        color = room_colors.get(room_class, '#FFFFFF')
                        class_name = room_names[room_class] if room_class < len(room_names) else f"Room_{room_class}"
                        
                        # Añadir clase como atributo de datos
                        polygon = dwg.polygon(
                            points=points,
                            fill=color,
                            class_='room'
                        )
                        polygon.attribs['data-class'] = class_name
                        dwg.add(polygon)
    
    # Dibujar icons
    for icon_class in range(1, 11):
        mask = (icons_pred == icon_class).astype(np.uint8)
        
        if np.any(mask):
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            
            for contour in contours:
                if len(contour) > 2:
                    epsilon = 0.5 * cv2.arcLength(contour, True)
                    approx = cv2.approxPolyDP(contour, epsilon, True)
                    
                    points = [(float(point[0][0]), float(point[0][1])) for point in approx]
                    
                    if len(points) >= 3:
                        color = icon_colors.get(icon_class, '#FF0000')
                        class_name = icon_names[icon_class] if icon_class < len(icon_names) else f"Icon_{icon_class}"
                        
                        polygon = dwg.polygon(
                            points=points,
                            fill=color,
                            class_='icon'
                        )
                        polygon.attribs['data-class'] = class_name
                        dwg.add(polygon)
    
    # Añadir información de metadatos
    metadata = dwg.g(id='metadata')
    metadata.add(dwg.desc(f'Floorplan segmentation - Rooms: {np.unique(rooms_pred)}, Icons: {np.unique(icons_pred)}'))
    dwg.add(metadata)
    
    dwg.save()
    print(f"SVG detallado guardado en: {output_path}")