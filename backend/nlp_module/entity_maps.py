# nlp_module/entity_maps.py

# Mapa de términos en español a la clase normalizada
# Esto es clave para entender el prompt del usuario.
TERM_TO_NORMALIZED_MAP = {
    "piso": "Floor",
    "pisos": "Floor",
    "nivel": "Floor",
    "niveles": "Floor",
    "planta": "Floor",
    "plantas": "Floor",
    "baño": "Bath",
    "baños": "Bath",
    "dormitorio": "Bedroom",
    "dormitorios": "Bedroom",
    "cuarto": "Bedroom",
    "cuartos": "Bedroom",
    "habitación": "Bedroom",
    "habitaciones": "Bedroom",
    "cocina": "Kitchen",
    "cocinas": "Kitchen",
    "sala": "LivingRoom",
    "salas": "LivingRoom",
    "living": "LivingRoom",
    "comedor": "Dining",
    "comedores": "Dining",
    "garaje": "Garage",
    "garajes": "Garage",
    "cochera": "Garage",
    "cocheras": "Garage",
    "bodega": "Storage",
    "bodegas": "Storage",
    "almacén": "Storage",
    "depósito": "Storage",
    "ingreso": "Entry",
    "ingresos": "Entry",
    "entrada": "Entry",
    "entradas": "Entry",
    "exterior": "Outdoor",
    "exteriores": "Outdoor",
    "patio": "Outdoor",
    "terraza": "Outdoor",
}

# Mapa de clase normalizada a etiqueta en español para el JSON final (tomado de tu script)
NORMALIZED_TO_ES_MAP = {
    "Bath": "Baños",
    "Bedroom": "Dormitorios",
    "Kitchen": "Cocina",
    "LivingRoom": "Sala",
    "Dining": "Comedor",
    "Entry": "Ingreso",
    "Garage": "Garaje",
    "Storage": "Bodega",
    "Outdoor": "Exterior",
    "Room": "Ambientes", # Clase genérica por si algo no calza
}

# Este mapa es para la sección "clases_normalizadas" del JSON
# Lo mantenemos separado por si hay alguna lógica distinta en el futuro.
NORMALIZED_CLASSES = set(NORMALIZED_TO_ES_MAP.keys())