import os
import base64
from datetime import datetime
from typing import Iterable, Tuple, List, Union
from PIL import Image  

from django.conf import settings
from openai import OpenAI

try:
    # Para reintentar sin parámetros opcionales si el modelo los rechaza.
    from openai import BadRequestError
except Exception:  # pragma: no cover - compatibilidad de versiones del SDK
    BadRequestError = Exception


# ===================== CONSTANTES Y CONFIGURACIÓN =====================

# Dimensiones de referencia en metros
PUERTA_ANCHO = 0.90
ESCALERA_ANCHO = 1.20
DORMITORIO_MINIMO = 9.0   # m²
BANO_MINIMO = 3.5         # m²
COCINA_MINIMO = 6.0       # m²
SALA_MINIMO = 12.0        # m²

GPT_IMAGE_ALLOWED_SIZES = ("1024x1024", "1024x1536", "1536x1024")

# Modelo de imagen de OpenAI (familia gpt-image).
# gpt-image-1.5 es el modelo con el que se generaron los planos de referencia
# (calidad/disposición del 19/06). gpt-image-2 cambió la salida, así que se
# mantiene 1.5 para conservar esa calidad.
OPENAI_IMAGE_MODEL = "gpt-image-1.5"

# Resolución del PLANO final (PNG que se guarda como Asset y se muestra/edita).
# Escala con la cantidad de ambientes: más habitaciones => más detalle/resolución.
# FloorTrans reduce la imagen a <=512 px por su cuenta para inferir, así que aquí
# priorizamos resolución y nitidez para visualización y vectorización SVG.
RES_DPI = 96
RES_LADO_MIN = 1024     # lado largo (px) para pocas habitaciones (~3)
RES_LADO_MAX = 1600     # lado largo (px) para muchas habitaciones (~11)
ROOMS_REF_MIN = 3
ROOMS_REF_MAX = 11

# ===================== Image Processing =====================

def reducir_resolucion(imagen_path: str, salida_path: str, escala: float = 0.5, metodo_remuestreo: str = 'nearest') -> str:
    """
    Reduce la resolución de una imagen según los parámetros especificados.
    
    Args:
        imagen_path: Ruta de la imagen original
        salida_path: Ruta donde se guardará la imagen reducida
        escala: Factor de escala (0.5 para reducir a la mitad)
        metodo_remuestreo: Método de remuestreo ('nearest', 'bilinear', 'bicubic', 'lanczos')
    
    Returns:
        Ruta de la imagen reducida
    """
    metodos = {
        'nearest': Image.NEAREST,
        'bilinear': Image.BILINEAR,
        'bicubic': Image.BICUBIC,
        'lanczos': Image.LANCZOS
    }
    
    with Image.open(imagen_path) as img:
        ancho_original, alto_original = img.size
        nuevo_ancho = int(ancho_original * escala)
        nuevo_alto = int(alto_original * escala)
        
        print(f"Reducción de imagen: {ancho_original}x{alto_original} -> {nuevo_ancho}x{nuevo_alto} (escala: {escala}, método: {metodo_remuestreo})")
        
        img_reducida = img.resize(
            (nuevo_ancho, nuevo_alto),
            resample=metodos.get(metodo_remuestreo, Image.NEAREST)
        )
        
        img_reducida.save(salida_path)
        
    return salida_path


# ===================== utils =====================

def _coords_to_str(distrib_coords: Iterable[Tuple[float, float]]) -> str:
  

    out: List[str] = []
    for p in distrib_coords or []:
        if isinstance(p, dict):
            x, y = p.get("x"), p.get("y")
        else:
            x, y = p[0], p[1]
        out.append(f"({x},{y})")
    return ", ".join(out)


def _extraer_bbox(distrib_coords) -> Tuple[float, float, float, float]:
   
    if not distrib_coords:
        return 0.0, 0.0, 1.0, 1.0

    coords = []
    for p in distrib_coords:
        if isinstance(p, dict):
            x, y = p.get("x", 0), p.get("y", 0)
        else:
            x, y = p[0], p[1]
        coords.append((float(x), float(y)))

    xs = [x for x, _ in coords]
    ys = [y for _, y in coords]

    return min(xs), min(ys), max(xs), max(ys)


def _calcular_ratio_distribucion(distrib_coords) -> float:
    min_x, min_y, max_x, max_y = _extraer_bbox(distrib_coords)
    width = max_x - min_x
    height = max_y - min_y

    if height <= 0:
        return 1.0

    return width / height


def _calcular_dimensiones_metros(metros_por_piso: float, distrib_coords) -> Tuple[float, float]:
  
    if metros_por_piso <= 0:
        return 1.0, 1.0

    min_x, min_y, max_x, max_y = _extraer_bbox(distrib_coords)
    width_px = max_x - min_x
    height_px = max_y - min_y

    if width_px <= 0 or height_px <= 0:
        lado = metros_por_piso ** 0.5
        return lado, lado

    ratio = width_px / height_px
    # ancho * alto = área, ancho/alto = ratio => ancho = sqrt(area*ratio)
    ancho_m = (metros_por_piso * ratio) ** 0.5
    alto_m = metros_por_piso / max(ancho_m, 1e-6)
    return ancho_m, alto_m


def _calcular_tamano_imagen(metros_por_piso: float, distrib_coords) -> str:
    """
    Elige el lienzo de gpt-image-1 SEGÚN LA FORMA del lote (no según el área).

    La orientación es lo único que importa para que el plano quepa COMPLETO:
    un lote vertical/alargado necesita lienzo vertical (1024x1536) y uno
    apaisado necesita lienzo horizontal (1536x1024). Forzar un lienzo cuadrado
    para un lote muy alargado es la causa principal de planos recortados.
    """
    ratio = _calcular_ratio_distribucion(distrib_coords)  # ancho / alto

    if ratio >= 1.25:      # claramente apaisado
        return "1536x1024"
    if ratio <= 0.80:      # claramente vertical / en franja
        return "1024x1536"
    return "1024x1024"     # prácticamente cuadrado


def _contar_habitaciones(rooms: list) -> int:
    return sum(max(0, int((r or {}).get("count", 0) or 0)) for r in (rooms or []))


def _calcular_resolucion_objetivo(rooms: list, gen_w: int, gen_h: int) -> Tuple[int, int]:
    """
    Resolución del plano final, preservando la proporción ya generada por gpt-image.

    El LADO LARGO crece con la cantidad de ambientes (más habitaciones => más
    detalle/resolución): ~1024 px para 3 ambientes hasta ~1600 px para 11. P. ej.
    6 ambientes ≈ 1240 px de lado largo, coherente con planos de referencia de
    ~1241x1161 px. La proporción ancho/alto se conserva (no se deforma el plano).
    """
    total = _contar_habitaciones(rooms)
    total = max(ROOMS_REF_MIN, min(ROOMS_REF_MAX, total or ROOMS_REF_MIN))
    frac = (total - ROOMS_REF_MIN) / float(ROOMS_REF_MAX - ROOMS_REF_MIN)
    lado_largo = int(round(RES_LADO_MIN + frac * (RES_LADO_MAX - RES_LADO_MIN)))

    lado_gen = max(int(gen_w), int(gen_h)) or 1
    escala = lado_largo / float(lado_gen)
    return max(1, int(round(gen_w * escala))), max(1, int(round(gen_h * escala)))


def _exportar_plano_alta_resolucion(
    src_path: str, dst_path: str, target_wh: Tuple[int, int]
) -> str:
    """
    Reescala el PNG generado a la resolución objetivo (LANCZOS), lo guarda en
    RGBA (32 bits) y a 96 ppp. Es la imagen que se registra como Asset y se ve
    en el editor; FloorTrans la reduce por su cuenta a <=512 px para inferir.
    """
    with Image.open(src_path) as img:
        img = img.convert("RGBA")  # 32 bits (RGBA), como el plano de referencia
        if img.size != tuple(target_wh):
            img = img.resize(target_wh, resample=Image.LANCZOS)
        img.save(dst_path, format="PNG", dpi=(RES_DPI, RES_DPI))
    return dst_path


def _calcular_metros_por_habitacion(metros_totales: float, rooms: list) -> dict:
    """Calcula metros cuadrados aproximados por tipo de habitación."""
    if not rooms:
        return {}

    
    total_habitaciones = sum(room.get("count", 0) for room in rooms)
    if total_habitaciones == 0:
        return {}

    metros_por_tipo = {}
    for room in rooms:
        label = room.get("label", "").lower()
        count = room.get("count", 0)

        if "dormitorio" in label or "habitación" in label or "cuarto" in label:
            metros_por_tipo[label] = max(DORMITORIO_MINIMO, metros_totales * 0.7 / total_habitaciones)
        elif "baño" in label or "aseo" in label:
            metros_por_tipo[label] = BANO_MINIMO
        elif "cocina" in label:
            metros_por_tipo[label] = max(COCINA_MINIMO, metros_totales * 0.15)
        elif "sala" in label or "living" in label or "estar" in label:
            metros_por_tipo[label] = max(SALA_MINIMO, metros_totales * 0.25)
        elif "comedor" in label:
            metros_por_tipo[label] = metros_totales * 0.15
        else:
            metros_por_tipo[label] = metros_totales / total_habitaciones

    return metros_por_tipo


def _validar_viabilidad_plan(metros_por_piso: float, rooms: list) -> str:
    """Valida si el plano es viable según metros disponibles y habitaciones solicitadas."""
    if not rooms:
        return ""

    metros_requeridos = 0
    for room in rooms:
        label = room.get("label", "").lower()
        count = room.get("count", 0)

        if "dormitorio" in label or "habitación" in label:
            metros_requeridos += DORMITORIO_MINIMO * count
        elif "baño" in label or "aseo" in label:
            metros_requeridos += BANO_MINIMO * count
        elif "cocina" in label:
            metros_requeridos += COCINA_MINIMO
        elif "sala" in label or "living" in label:
            metros_requeridos += SALA_MINIMO

    metros_requeridos *= 1.2

    if metros_requeridos > metros_por_piso:
        return f"ADVERTENCIA: Los {metros_por_piso:.1f}m² disponibles pueden ser insuficientes. "

    return ""


def _describir_forma_lote(distrib_coords) -> Tuple[str, bool]:
    """
    Describe la forma del lote de manera PROPORCIONAL (no en píxeles).

    El frontend solo permite rectángulos, así que la relación ancho:alto basta
    para describir la forma exacta. Pasar coordenadas en píxeles a gpt-image-1
    no es fiable: el modelo no respeta coordenadas exactas y, además, el lienzo
    de salida puede tener otro tamaño que el PNG de distribución, lo que provoca
    planos desalineados o recortados. Una descripción proporcional es robusta.

    Devuelve (descripcion, es_forma_extrema). `es_forma_extrema` marca lotes
    muy alargados (>= 2.2:1), que son los que el modelo tiende a recortar.
    """
    ratio = _calcular_ratio_distribucion(distrib_coords)  # ancho / alto

    if 0.88 <= ratio <= 1.14:
        return "El terreno es un RECTÁNGULO prácticamente CUADRADO.", False

    if ratio > 1.0:
        veces = ratio
        desc = (
            f"El terreno es un RECTÁNGULO HORIZONTAL (apaisado), "
            f"aproximadamente {veces:.1f} veces más ANCHO que alto."
        )
    else:
        veces = 1.0 / max(ratio, 1e-6)
        desc = (
            f"El terreno es un RECTÁNGULO VERTICAL (en franja), "
            f"aproximadamente {veces:.1f} veces más ALTO que ancho."
        )

    return desc, (veces >= 2.2)


def _tipos_solicitados(rooms: list) -> set:
    """Conjunto de tipos de ambiente (con count > 0) presentes en `rooms`."""
    tipos = set()
    for r in (rooms or []):
        if r.get("count", 0) <= 0:
            continue
        label = (r.get("label") or "").lower()
        if "cocina" in label:
            tipos.add("cocina")
        elif "baño" in label or "bano" in label or "aseo" in label:
            tipos.add("bano")
        elif "dormitorio" in label or "habitaci" in label or "cuarto" in label:
            tipos.add("dormitorio")
        elif "sala" in label or "living" in label or "estar" in label:
            tipos.add("sala")
        elif "comedor" in label:
            tipos.add("comedor")
    return tipos


def build_prompt_text(
    metros: float,
    pisos: int,
    distrib_coords,
    prompt_text: str,
    entrance_index: int = None,
    rooms: list = None,
    current_floor: int = None,
) -> str:

    metros_por_piso = metros / max(pisos, 1)

    ancho_m, alto_m = _calcular_dimensiones_metros(metros_por_piso, distrib_coords)

    validacion_text = _validar_viabilidad_plan(metros_por_piso, rooms)

    metros_habitaciones = _calcular_metros_por_habitacion(metros_por_piso, rooms)

    rooms_text = ""
    if rooms:
        rooms_desc = []
        for r in rooms:
            count = r.get("count", 0)
            label = r.get("label", "")
            if count > 0:
                room_key = label.lower()
                metros_sugeridos = metros_habitaciones.get(
                    room_key, metros_por_piso * 0.8 / len(rooms)
                )
                rooms_desc.append(
                    f"EXACTAMENTE {count} {label} (aprox {metros_sugeridos:.1f}m² cada uno)"
                )

        if rooms_desc:
            rooms_text = (
                "INCLUIR SOLAMENTE estas habitaciones: "
                + ", ".join(rooms_desc)
                + ". "
            )
            rooms_text += (
                "IGNORAR COMPLETAMENTE cualquier solicitud de habitaciones "
                "adicionales en las instrucciones del usuario. "
            )

    # Tipos de ambiente realmente pedidos (para reglas de distribución y mobiliario).
    tipos_pedidos = _tipos_solicitados(rooms)

    # Regla de distribución: la cocina debe ir en un cuarto aparte, no en el living.
    layout_rules = ""
    if "cocina" in tipos_pedidos:
        layout_rules += (
            "DISTRIBUCIÓN: La COCINA debe ser una habitación CERRADA e INDEPENDIENTE, "
            "delimitada por sus propios muros y conectada mediante una puerta; NO la "
            "integres con la sala ni con el comedor (nada de cocina abierta tipo "
            "'open space'). "
        )

    entrance_text = ""
    if entrance_index and current_floor == 1:
        pos = ""
        if entrance_index == 1:
            pos = "en la pared SUPERIOR IZQUIERDA (Noroeste)"
        elif entrance_index == 2:
            pos = "en la pared SUPERIOR CENTRAL (Norte)"
        elif entrance_index == 3:
            pos = "en la pared SUPERIOR DERECHA (Noreste)"
        elif entrance_index == 4:
            pos = "en la pared IZQUIERDA SUPERIOR (Oeste-Norte)"
        elif entrance_index == 5:
            pos = "en la pared IZQUIERDA CENTRAL (Oeste)"
        elif entrance_index == 6:
            pos = "en la pared IZQUIERDA INFERIOR (Oeste-Sur)"
        elif entrance_index == 7:
            pos = "en la pared INFERIOR DERECHA (Sureste)"
        elif entrance_index == 8:
            pos = "en la pared INFERIOR CENTRAL (Sur)"
        elif entrance_index == 9:
            pos = "en la pared INFERIOR IZQUIERDA (Suroeste)"
        elif entrance_index == 10:
            pos = "en la pared DERECHA INFERIOR (Este-Sur)"
        elif entrance_index == 11:
            pos = "en la pared DERECHA CENTRAL (Este)"
        elif entrance_index == 12:
            pos = "en la pared DERECHA SUPERIOR (Este-Norte)"

        if pos:
            entrance_text = (
                f"La entrada principal debe estar ubicada {pos} del plano. "
            )

    floor_text = ""
    escaleras_text = ""
    if current_floor:
        if pisos > 1:
            floor_text = f"Este es el PISO {current_floor} de {pisos}. "
            if current_floor > 1:
                escaleras_text = (
                    f"Incluir escaleras de {ESCALERA_ANCHO:.2f}m de ancho "
                    f"que conecten con el piso {current_floor-1}. "
                )
            elif current_floor == 1 and pisos > 1:
                escaleras_text = (
                    f"Incluir escaleras de {ESCALERA_ANCHO:.2f}m de ancho "
                    "para acceso a pisos superiores. "
                )

    # INSTRUCCIONES DETALLADAS SOBRE ESCALA Y DIMENSIONES
    scale_instructions = (
        f"ESCALA Y SUPERFICIE: Este plano representa aproximadamente "
        f"{metros_por_piso:.1f} m² en este piso"
        + (f" (total {metros:.1f} m² en todos los pisos). " if pisos > 1 else ". ")
        + f"Interpreta el polígono de distribución como un rectángulo equivalente de "
        f"aprox {ancho_m:.1f}m de ANCHO por {alto_m:.1f}m de ALTO. "
        f"Una puerta individual mide EXACTAMENTE {PUERTA_ANCHO:.2f} metros de ancho; "
        "usa esta medida como UNIDAD BASE de escala para dimensionar TODO el plano: "
        "muros, ventanas, pasillos y MUEBLES. "
        "Los muros deben ser GRUESOS y bien visibles (aprox 0.20–0.30m, alrededor de "
        "un cuarto del ancho de una puerta), NUNCA líneas finas. "
        "Los MUEBLES se dibujan a ESCALA REAL y GRANDES, ocupando una fracción "
        "realista de cada habitación (p. ej. una cama doble mide ~1.5 veces el ancho "
        "de una puerta); NUNCA como iconos diminutos perdidos en el ambiente. "
    )

    # INSTRUCCIONES MEJORADAS SOBRE DISTRIBUCIÓN (proporcional, no en píxeles)
    descripcion_forma, forma_extrema = _describir_forma_lote(distrib_coords)

    distribution_instructions = (
        f"FORMA DEL TERRENO (OBLIGATORIA): {descripcion_forma} "
        "El plano DEBE respetar EXACTAMENTE esa proporción ancho:alto. "
        "NO lo hagas más cuadrado, NO lo ensanches ni lo estires para llenar la imagen. "
        "Dibuja PRIMERO el contorno exterior del edificio como un rectángulo cerrado "
        "con esa proporción y distribuye los muros y habitaciones en su interior, "
        "respetando la escala descrita. "
        "Todas las habitaciones deben ser volúmenes cerrados por muros, "
        "conectados entre sí únicamente mediante puertas. "
    )

    # ENCUADRE: principal defensa contra planos recortados / incompletos.
    framing_instructions = (
        "ENCUADRE (MUY IMPORTANTE): El plano COMPLETO debe verse dentro de la imagen, "
        "centrado y con un MARGEN BLANCO de al menos 8% en los cuatro lados. "
        "NINGÚN muro ni habitación puede tocar ni sobresalir del borde de la imagen. "
        "Nunca recortes el plano. "
    )
    if forma_extrema:
        framing_instructions += (
            "Como el edificio es una franja muy alargada, dibújalo a ESCALA REAL "
            "ocupando solo una banda estrecha y centrada, y deja amplio espacio BLANCO "
            "en los lados más largos. Es preferible un plano pequeño pero COMPLETO "
            "antes que uno grande y recortado: no agrandes el edificio para llenar el lienzo. "
        )

    # INSTRUCCIONES DE ESTILO + MOBILIARIO (alineadas a FloorTrans / CubiCasa5K).
    # El segmentador reconoce ICONOS concretos (inodoro, lavabo, bañera,
    # electrodoméstico/estufa, chimenea) y deduce el TIPO de habitación a partir
    # de los aparatos presentes. Por eso los aparatos correctos en cada ambiente
    # mejoran tanto la detección de iconos como la clasificación de habitaciones.
    estilo_base = (
        "ESTILO DE DIBUJO (plano CAD limpio, optimizado para FloorTrans / CubiCasa5K): "
        "vista estrictamente CENITAL, en BLANCO Y NEGRO, fondo BLANCO puro, líneas "
        "negras nítidas, SIN color, SIN sombras, SIN texturas, SIN perspectiva ni "
        "estilo artístico. "
        "MUROS: relleno NEGRO sólido, GRUESOS y bien marcados en TODO el plano; los "
        "muros EXTERIORES más gruesos (~0.25–0.30m) que los INTERIORES (~0.15–0.20m), "
        "pero CONSISTENTES entre sí (mismo grosor para muros del mismo tipo, sin "
        "variaciones caprichosas). Evita por completo los muros dibujados como líneas "
        "finas. Todos los muros forman contornos perfectamente CERRADOS y ORTOGONALES "
        "(ángulos rectos). "
        "PUERTAS: hueco (vano) en el muro del ANCHO de una puerta (~0.90m), con la "
        "HOJA como una línea recta y su ARCO DE BARRIDO de 90° (un cuarto de círculo "
        "bien visible) que indica hacia dónde abre. Cada puerta debe ser CLARAMENTE "
        "reconocible e inconfundible con una ventana. "
        "VENTANAS: hueco en el MURO EXTERIOR que conserva EXACTAMENTE el MISMO GROSOR "
        "del muro (no se adelgaza), relleno en BLANCO y cruzado a lo largo por una "
        "DOBLE o TRIPLE línea fina recta y paralela al muro (estilo CAD) que ocupa "
        "todo el grosor; así la ventana mantiene el ancho del muro pero se distingue "
        "de su relleno negro macizo. Las ventanas NUNCA llevan arco. "
        "Puertas (con arco curvo) y ventanas (banda blanca con líneas paralelas dentro "
        "del muro) deben verse claramente DIFERENTES entre sí y diferenciadas de los "
        "muros y del mobiliario. "
        "Dibuja cada mueble o aparato como un SÍMBOLO DE PLANTA simple, GRANDE y "
        "reconocible, a escala real respecto a las puertas y los muros (NUNCA iconos "
        "diminutos), con un pequeño espacio entre el aparato y los muros para que se "
        "distingan. "
        "No dibujes texto, números, cotas ni etiquetas dentro del plano. "
    )

    # Bloques de aparatos por tipo de ambiente (se incluyen solo si se pidieron).
    bloques_mobiliario = {
        "bano": (
            "BAÑO (incluir SIEMPRE y OBLIGATORIAMENTE inodoro y lavabo, GRANDES y "
            "bien dibujados, son la clave para reconocerlo): "
            "INODORO en planta = tanque rectangular contra el muro + taza ovalada "
            "(~0.4x0.7m). "
            "LAVABO = óvalo o círculo (~0.5x0.4m) con un punto central (desagüe) sobre "
            "un mueble. "
            "DUCHA = cuadrado de ~0.9x0.9m con una diagonal y un punto de desagüe, "
            "o BAÑERA = rectángulo de ~0.7x1.7m con interior redondeado y desagüe en un extremo. "
        ),
        "cocina": (
            "COCINA, en su cuarto propio (incluir SIEMPRE y OBLIGATORIAMENTE estos "
            "elementos, GRANDES y bien definidos): "
            "MESÓN/ENCIMERA con REPISAS = banda continua de ~0.6m de profundidad en "
            "LÍNEA o en L pegada a los muros, con la estufa y el fregadero integrados. "
            "ESTUFA/COCINA bien marcada = cuadrado de ~0.6x0.6m con 4 círculos (quemadores). "
            "FREGADERO = rectángulo con uno o dos óvalos interiores y un grifo. "
            "FRIGORÍFICO = cuadrado de ~0.6m con una marca de puerta. "
        ),
        "sala": (
            "SALA / LIVING (incluir SIEMPRE y OBLIGATORIAMENTE mobiliario de estar GRANDE): "
            "SOFÁ amplio = rectángulo (~0.9x2.0m) con respaldo y reposabrazos marcados "
            "y los cojines como subdivisiones internas (puede añadirse un segundo sofá o sillón). "
            "MESA DE CENTRO = rectángulo u óvalo (~0.6x1.1m) frente al sofá. "
            "TV / MUEBLE DE TV = rectángulo fino y alargado contra el muro de enfrente, "
            "con la TV como una banda delgada encima. "
        ),
        "dormitorio": (
            "DORMITORIO (incluir SIEMPRE y OBLIGATORIAMENTE estos muebles, GRANDES): "
            "CAMA = rectángulo (1.4x2.0m doble o 0.9x2.0m individual) con la almohada "
            "como una banda en la cabecera; MESA DE NOCHE = cuadradito a un lado; "
            "ARMARIO/REPISAS = rectángulo alargado y poco profundo (~0.6m) contra un "
            "muro, con línea de puertas. "
        ),
        "comedor": (
            "COMEDOR: MESA grande = rectángulo u óvalo central (~0.9x1.6m) con 4–6 "
            "SILLAS (cuadraditos) claramente visibles alrededor. "
        ),
    }

    tipos = tipos_pedidos or set(bloques_mobiliario.keys())
    # Orden estable y priorizando los ambientes con iconos más distintivos.
    orden = ["bano", "cocina", "sala", "dormitorio", "comedor"]
    furniture_instructions = estilo_base + "".join(
        bloques_mobiliario[t] for t in orden if t in tipos
    )

    # Instrucción final robusta
    final_instruction = (
        "CRITERIOS ESTRICTOS: Las habitaciones especificadas en los parámetros son "
        "las ÚNICAS permitidas. La distribución debe ser lógica y realista "
        "considerando los metros disponibles, respetando circulaciones y "
        "dimensiones mínimas. Si las instrucciones del usuario son contradictorias "
        "con la viabilidad espacial o con una planta arquitectónica funcional, "
        "priorizar siempre la funcionalidad arquitectónica. "
        "El resultado debe ser un plano arquitectónico limpio en blanco y negro, "
        "de líneas claras y cerradas, sin texto ni símbolos decorativos extras."
    )

    return (
        f"Genera un plano arquitectónico en 2D (vista en planta) de {metros_por_piso:.1f} m². "
        f"{validacion_text}"
        f"{scale_instructions}"
        f"{floor_text}"
        f"{distribution_instructions}"
        f"{framing_instructions}"
        f"{entrance_text}"
        f"{escaleras_text}"
        f"{rooms_text}"
        f"{layout_rules}"
        f"Instrucciones adicionales del usuario (solo considerar distribución interna): {prompt_text}. "
        f"{furniture_instructions}"
        "Cumple criterios de Neufert para dimensiones mínimas, circulaciones y ventilación. "
        f"{final_instruction}"
    )


def _get_openai_client() -> OpenAI:
    api_key = getattr(settings, "OPENAI_API_KEY", None) or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY no está definido en el entorno.")
    return OpenAI(api_key=api_key)


def generate_floorplan_image(
    metros: float,
    pisos: int,
    distrib_coords,
    prompt_text: str,
    output_dir: str,
    size: str = None,
    entrance_index: int = None,
    rooms: list = None,
    current_floor: int = 1,
) -> str:
   
  
    validate_floorplan_parameters(metros, pisos, rooms)

    metros_por_piso = metros / max(pisos, 1)

    if size is None:
        size = _calcular_tamano_imagen(metros_por_piso, distrib_coords)
        print(f"Tamaño de imagen calculado automáticamente: {size}")

    if size not in GPT_IMAGE_ALLOWED_SIZES:
        print(
            f"[Aviso] Tamaño '{size}' no es válido para {OPENAI_IMAGE_MODEL}. "
            "Usando '1024x1024' por defecto."
        )
        size = "1024x1024"

    os.makedirs(output_dir, exist_ok=True)

    client = _get_openai_client()
    raw_path = None
    final_path = None

    try:
        # SIEMPRE generamos UNA sola imagen (la del piso indicado por current_floor).
        # Los pisos superiores se duplican a partir de este plano para mantener la
        # misma estructura (regenerar produce inconsistencias estructurales).
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        suffix = f"_piso{current_floor}" if (pisos and pisos > 1) else ""
        raw_path = os.path.join(output_dir, f"plan_{timestamp}{suffix}_raw.png")
        final_path = os.path.join(output_dir, f"plan_{timestamp}{suffix}.png")

        final_prompt = build_prompt_text(
            metros,
            pisos,
            distrib_coords,
            prompt_text,
            entrance_index,
            rooms,
            current_floor=current_floor,
        )

        print(f"Generando plano (piso {current_floor} de {pisos}) con tamaño {size}:")
        print(final_prompt)

        # Aprovechamos las capacidades de gpt-image: fondo OPACO (blanco, no
        # transparente) y PNG sin pérdida -> líneas más limpias para el ML.
        gen_kwargs = dict(
            model=OPENAI_IMAGE_MODEL,
            prompt=final_prompt,
            size=size,
            n=1,
            quality="high",          # máxima legibilidad de líneas
            background="opaque",     # fondo blanco sólido (no transparente)
            output_format="png",     # PNG lossless (sin artefactos JPEG)
        )
        try:
            result = client.images.generate(**gen_kwargs)
        except BadRequestError as e_params:
            # Si esta versión del modelo no acepta algún parámetro opcional,
            # reintentamos solo con los parámetros básicos garantizados.
            print(
                f"[Aviso] {OPENAI_IMAGE_MODEL} rechazó parámetros opcionales "
                f"({e_params}); reintentando con parámetros básicos."
            )
            result = client.images.generate(
                model=OPENAI_IMAGE_MODEL,
                prompt=final_prompt,
                size=size,
                n=1,
                quality="high",
            )

        b64 = result.data[0].b64_json
        with open(raw_path, "wb") as f:
            f.write(base64.b64decode(b64))

        # Exportar el plano a su resolución final (escala con la cantidad de
        # ambientes), preservando la proporción, en RGBA a 96 ppp. FloorTrans
        # reduce la imagen a <=512 px por su cuenta, así que no perdemos detalle
        # para el ML y, a la vez, entregamos un plano nítido para visualización.
        with Image.open(raw_path) as _img:
            gen_w, gen_h = _img.size
        target_wh = _calcular_resolucion_objetivo(rooms, gen_w, gen_h)
        _exportar_plano_alta_resolucion(raw_path, final_path, target_wh)
        print(
            f"Plano final {target_wh[0]}x{target_wh[1]} @ {RES_DPI}ppp "
            f"guardado en: {final_path}"
        )

        # El PNG crudo de gpt-image ya no se necesita.
        try:
            os.remove(raw_path)
        except Exception:
            pass

        return os.fspath(final_path)

    except Exception as e:
        for fp in (raw_path, final_path):
            try:
                if fp and os.path.exists(fp):
                    os.remove(fp)
            except Exception:
                pass
        raise RuntimeError(f"Error generando plano: {str(e)}")



def validate_floorplan_parameters(metros: float, pisos: int, rooms: list = None) -> None:
    """Valida los parámetros de entrada con criterios arquitectónicos."""
    if metros <= 0:
        raise ValueError("Los metros cuadrados deben ser mayores a 0")

    if pisos <= 0 or pisos > 10:
        raise ValueError("El número de pisos debe estar entre 1 y 10")

    # Validar metros mínimos por piso
    metros_por_piso = metros / pisos
    if metros_por_piso < 15:
        raise ValueError(
            f"Los metros por piso ({metros_por_piso:.1f}m²) son insuficientes para un diseño viable"
        )

    if rooms:
        total_habitaciones = sum(room.get("count", 0) for room in rooms)
        if total_habitaciones == 0:
            raise ValueError("Debe especificar al menos una habitación")

        for room in rooms:
            count = room.get("count", 0)
            if count < 0:
                raise ValueError(
                    f"El conteo de {room.get('label', 'habitación')} no puede ser negativo"
                )

            # Validar cantidad máxima por tipo
            label = room.get("label", "").lower()
            if "baño" in label and count > 4:
                raise ValueError(
                    f"Demasiados baños ({count}) para los metros disponibles"
                )
