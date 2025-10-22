import spacy
from spacy.matcher import Matcher
from collections import defaultdict

from .patterns import PATTERNS, TEXT_TO_INT, room_terms
from .entity_maps import TERM_TO_NORMALIZED_MAP, NORMALIZED_TO_ES_MAP

# Cargar el modelo de spaCy (hacerlo una vez para eficiencia)
try:
    nlp = spacy.load("es_core_news_lg")
except OSError:
    # Esto ayuda en entornos donde el modelo se descarga después.
    print("Descargando modelo 'es_core_news_lg'...")
    spacy.cli.download("es_core_news_lg")
    nlp = spacy.load("es_core_news_lg")
    
def _extract_entities(text: str) -> dict:
    """Extrae la cantidad de pisos y de cada tipo de ambiente del texto."""
    doc = nlp(text.lower())
    matcher = Matcher(nlp.vocab)

    for name, pattern in PATTERNS.items():
        matcher.add(name, [pattern])

    matches = matcher(doc)
    
    entities = defaultdict(int)
    total_floors = 1 # Por defecto, si no se especifica, es una casa de 1 piso

    # Usamos un set para no contar dos veces la misma coincidencia
    processed_matches = set()

    for match_id, start, end in matches:
        span = doc[start:end]
        if span.text in processed_matches:
            continue
        processed_matches.add(span.text)

        rule_id_string = nlp.vocab.strings[match_id]
        
        # Primero, buscar el número
        num_token = span[0]
        count = 1
        if num_token.like_num:
            try:
                count = int(num_token.text)
            except ValueError:
                count = TEXT_TO_INT.get(num_token.text, 1)
        
        # Segundo, identificar el tipo de ambiente
        room_token_lemma = span[-1].lemma_
        
        if rule_id_string == "floor_count":
            total_floors = count
            continue

        if room_token_lemma in TERM_TO_NORMALIZED_MAP:
            normalized_class = TERM_TO_NORMALIZED_MAP[room_token_lemma]
            entities[normalized_class] += count
            
    # Manejar caso "una casa de dos pisos" sin mencionar explícitamente "una sala", etc.
    # Si no se detectan ambientes, pero sí pisos, se puede añadir una lógica por defecto.
    
    return {"total_floors": total_floors, "rooms": dict(entities)}

def _distribute_rooms_heuristics(entities: dict) -> list:
    """
    Aplica reglas heurísticas para distribuir los ambientes en los pisos.
    Este es el núcleo de la "inferencia".
    """
    total_floors = entities.get("total_floors", 1)
    rooms = entities.get("rooms", {})
    
    # Definir prioridades de ubicación
    floor_1_priority = {"LivingRoom", "Kitchen", "Dining", "Entry", "Garage", "Outdoor"}
    upper_floor_priority = {"Bedroom"}

    # Inicializar la estructura de pisos
    floors_dist = {i: defaultdict(int) for i in range(1, total_floors + 1)}

    # Copia de las habitaciones para poder modificarlas
    remaining_rooms = rooms.copy()

    # 1. Asignar habitaciones de prioridad a su piso típico
    if total_floors > 1:
        # Piso 1
        for room, count in list(remaining_rooms.items()):
            if room in floor_1_priority:
                floors_dist[1][room] = count
                del remaining_rooms[room]
        
        # Pisos superiores (distribuir dormitorios equitativamente si hay más de un piso superior)
        for room, count in list(remaining_rooms.items()):
            if room in upper_floor_priority:
                # Lógica simple: todos los dormitorios al piso 2.
                # Se podría mejorar para distribuir entre piso 2, 3, etc.
                floors_dist[2][room] = count
                del remaining_rooms[room]

    # 2. Asignar Baños (caso especial y común)
    if "Bath" in remaining_rooms:
        bath_count = remaining_rooms["Bath"]
        if total_floors > 1 and floors_dist[2]["Bedroom"] > 0:
            # Si hay dormitorios arriba, asignar tantos baños como dormitorios, hasta agotar.
            assigned_to_upper = min(bath_count, floors_dist[2]["Bedroom"])
            floors_dist[2]["Bath"] += assigned_to_upper
            bath_count -= assigned_to_upper
            
            # Si queda al menos un baño, ponerlo en el piso 1 (baño de visitas)
            if bath_count > 0:
                floors_dist[1]["Bath"] += 1
                bath_count -= 1
            
            # Distribuir los restantes (si los hay) al piso de los dormitorios
            if bath_count > 0:
                floors_dist[2]["Bath"] += bath_count
        else:
            # Si no hay lógica clara, ponerlos todos en el piso 1
            floors_dist[1]["Bath"] = remaining_rooms["Bath"]

        del remaining_rooms["Bath"]

    # 3. Asignar el resto al piso 1 por defecto
    for room, count in remaining_rooms.items():
        floors_dist[1][room] = count

    # Si algún piso quedó vacío (poco probable pero posible), eliminarlo
    return {p: dict(r) for p, r in floors_dist.items() if r}


def _format_to_target_json(distributed_rooms: dict) -> dict:
    """Convierte la distribución de ambientes al formato JSON final."""
    output_json = {"Pisos": []}

    for floor_num, rooms in sorted(distributed_rooms.items()):
        resumen = {}
        clases_normalizadas = {}
        total_espacios = 0

        for norm_class, count in rooms.items():
            if norm_class in NORMALIZED_TO_ES_MAP:
                es_label = NORMALIZED_TO_ES_MAP[norm_class]
                resumen[es_label] = count
            
            clases_normalizadas[norm_class] = count
            total_espacios += count

        # NOTA: `clases_svg` no se puede inferir del prompt.
        # El prompt dice "2 baños", no "1 Sauna y 1 Shower".
        # Por ahora, podemos hacer que clases_svg sea igual a clases_normalizadas
        # o dejarlo vacío, ya que esa granularidad no existe en la entrada de texto.
        # Aquí optamos por una copia simple para mantener la estructura.
        clases_svg = clases_normalizadas.copy()

        floor_data = {
            "Piso": floor_num,
            "resumen": dict(sorted(resumen.items())),
            "clases_normalizadas": dict(sorted(clases_normalizadas.items())),
            "clases_svg": dict(sorted(clases_svg.items())), # Decisión de diseño: simplificar
            "total_espacios": total_espacios
        }
        output_json["Pisos"].append(floor_data)
        
    return output_json


# --- Función Principal que se llamará desde la Vista de Django ---
def process_prompt_to_json(prompt: str) -> dict:
    """
    Función orquestadora que toma el prompt y devuelve el JSON final.
    """
    if not prompt:
        return {"error": "El prompt no puede estar vacío."}

    # 1. Extraer entidades del texto
    entities = _extract_entities(prompt)
    if not entities["rooms"]:
        # Si no se encontró nada, devolver una estructura vacía o un error
        return {"Pisos": []}

    # 2. Distribuir ambientes en pisos
    distributed_rooms = _distribute_rooms_heuristics(entities)

    # 3. Formatear al JSON de salida
    final_json = _format_to_target_json(distributed_rooms)

    return final_json