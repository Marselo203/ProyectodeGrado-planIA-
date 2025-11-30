# plania_core/utils/class_maps.py
from __future__ import annotations
from typing import Dict, List, Tuple

# Universo mínimo para segmentación raster (puedes ampliarlo si tu GT segmenta más)
SEG_CLASSES = ["Background", "Wall", "Outdoor", "Room"]

# Universo de clases "normalizadas" (las que vienen en model.json -> clases_normalizadas)
# Puedes ajustar el orden; mantenlo estable entre entrenamiento e inferencia.
DEFAULT_NORMALIZED_CLASSES = [
    "Bedroom", "Bath", "Kitchen", "LivingRoom", "Room",
    "Entry", "Storage", "Garage", "Outdoor"
]

def normalized_vector(clases_normalizadas: dict, universe: list[str] = None):
    """
    Vector SIEMPRE de longitud len(universe).
    Las clases que no estén presentes en 'clases_normalizadas' se rellenan con 0.
    Clases extra (no en 'universe') se ignoran para mantener longitud constante.
    """
    if universe is None:
        universe = DEFAULT_NORMALIZED_CLASSES
    order = list(universe)
    vec = [int(clases_normalizadas.get(k, 0)) for k in order]
    return vec, order

def svg_vector(clases_svg: dict, universe: list[str] = None):
    if universe is None:
        universe = DEFAULT_SVG_CLASSES
    order = list(universe)
    vec = [int(clases_svg.get(k, 0)) for k in order]
    return vec, order

# Universo de clases "svg" (las que aparecen como etiquetas en el SVG de salida/GT)
DEFAULT_SVG_CLASSES = [
    "Bedroom", "Bath", "Kitchen", "LivingRoom", "Hall", "Lobby", "DraughtLobby",
    "Laundry", "Storage", "Utility", "Garage", "Balcony", "Outdoor", "Shower",
    "Entry", "Undefined"
]

def ensure_order(keys: List[str], universe: List[str]) -> List[str]:
    """Ordena keys según 'universe' y agrega las que falten al final."""
    ordered = [k for k in universe if k in keys]
    rest = [k for k in keys if k not in universe]
    return ordered + rest

# Mejorar en plania_core/utils/class_maps.py
def smart_requirement_normalization(piso_dict: Dict, terrain_area: float) -> Tuple[List[float], List[str]]:
    """
    Normaliza requisitos considerando el área disponible del terreno
    """
    clases = piso_dict.get("clases_normalizadas", {})
    base_vec, order = normalized_vector(clases)
    
    # Calcular área total requerida basada en estándares
    area_requirements = {
        "Bedroom": 12.0,    # m²
        "Bath": 4.0,
        "Kitchen": 8.0,
        "LivingRoom": 15.0,
        # ... otros
    }
    
    total_required_area = sum(base_vec[i] * area_requirements.get(order[i], 10.0) 
                            for i in range(len(base_vec)))
    
    # Escalar si excede capacidad del terreno
    if total_required_area > terrain_area * 0.8:  # Usar máximo 80% del terreno
        scale_factor = (terrain_area * 0.8) / total_required_area
        base_vec = [int(x * scale_factor) for x in base_vec]
    
    return base_vec, order

def requirement_from_json(
    piso_dict: Dict,
    use="normalized",
    norm_universe: List[str] = None,
    svg_universe: List[str] = None
) -> Tuple[List[int], List[str]]:
    """
    Extrae el vector de requisitos por piso (clases_normalizadas o clases_svg).
    """
    if use == "normalized":
        clases = piso_dict.get("clases_normalizadas", {})
        return normalized_vector(clases, norm_universe)
    elif use == "svg":
        clases = piso_dict.get("clases_svg", {})
        return svg_vector(clases, svg_universe)
    else:
        raise ValueError("use debe ser 'normalized' o 'svg'.")

def seg_num_classes() -> int:
    return len(SEG_CLASSES)
