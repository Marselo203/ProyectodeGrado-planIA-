# nlp_module/patterns.py
from nlp_module.entity_maps import TERM_TO_NORMALIZED_MAP

# Obtenemos una lista de todos los términos de habitaciones que conocemos
room_terms = [term for term, norm_class in TERM_TO_NORMALIZED_MAP.items() if norm_class != "Floor"]

# Patrón para "una casa", "un baño", "una sala" (número singular implícito)
# Usamos 'LOWER' para que no distinga mayúsculas/minúsculas.
# 'LEMMA' nos ayuda a capturar plurales (baño/baños).
singular_room_pattern = [
    {"LOWER": {"IN": ["un", "una", "el", "la"]}},
    {"LEMMA": {"IN": room_terms}, "OP": "+"} # OP:+ permite multi-palabra como "sala de estar"
]

# Patrón para "2 baños", "dos dormitorios" (número explícito)
# IS_DIGIT para números, o LIKE_NUM para palabras como "dos", "tres".
plural_room_pattern = [
    {"LIKE_NUM": True}, # Captura "2", "dos", "tres", etc.
    {"LEMMA": {"IN": room_terms}, "OP": "+"}
]

# Patrón específico para el número de pisos
floor_pattern = [
    {"LIKE_NUM": True},
    {"LEMMA": "piso"} # Usamos LEMMA para capturar "piso" y "pisos"
]

# Diccionario de todos los patrones para cargarlos fácilmente
PATTERNS = {
    "singular_room": singular_room_pattern,
    "plural_room": plural_room_pattern,
    "floor_count": floor_pattern,
}

# Mapeo de números en texto a enteros
TEXT_TO_INT = {
    'un': 1, 'una': 1, 'dos': 2, 'tres': 3, 'cuatro': 4,
    'cinco': 5, 'seis': 6, 'siete': 7, 'ocho': 8, 'nueve': 9, 'diez': 10
}