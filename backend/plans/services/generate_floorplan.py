import os
import base64
from datetime import datetime
from typing import Iterable, Tuple, List, Union
from PIL import Image  

from django.conf import settings
from openai import OpenAI


# ===================== CONSTANTES Y CONFIGURACIÓN =====================

# Dimensiones de referencia en metros
PUERTA_ANCHO = 0.90
ESCALERA_ANCHO = 1.20
DORMITORIO_MINIMO = 9.0   # m²
BANO_MINIMO = 3.5         # m²
COCINA_MINIMO = 6.0       # m²
SALA_MINIMO = 12.0        # m²

GPT_IMAGE_ALLOWED_SIZES = ("1024x1024", "1024x1536", "1536x1024")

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
   
    ratio = _calcular_ratio_distribucion(distrib_coords)

    if metros_por_piso <= 60:
        escala = "pequeno"
    elif metros_por_piso <= 150:
        escala = "medio"
    else:
        escala = "grande"

    if ratio > 1.3:  
        if escala in ("medio", "grande"):
            return "1536x1024"
        else:
           
            return "1024x1024"
    elif ratio < 0.7: 
        if escala in ("medio", "grande"):
            return "1024x1536"
        else:
            return "1024x1024"
    else:  
        return "1024x1024"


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


def build_prompt_text(
    metros: float,
    pisos: int,
    distrib_coords,
    prompt_text: str,
    entrance_index: int = None,
    rooms: list = None,
    current_floor: int = None,
) -> str:

    dist_str = _coords_to_str(distrib_coords)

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
        "usa esta medida como unidad base para todas las demás dimensiones "
        "(muros, pasillos, muebles). "
        "Los muros deben tener un grosor realista (aprox 0.15–0.20m). "
    )

    # INSTRUCCIONES MEJORADAS SOBRE DISTRIBUCIÓN
    distribution_instructions = (
        f"FORMA DEL TERRENO OBLIGATORIA: El plano DEBE estar contenido EXACTAMENTE "
        f"dentro del polígono definido por: {dist_str}. "
        "Dibuja PRIMERO el contorno exterior siguiendo estas coordenadas píxel a píxel. "
        "NO cambies la forma, NO la simplifiques, NO la hagas cuadrada si no lo es. "
        "La distribución interior (muros, habitaciones y circulaciones) debe adaptarse "
        "a esta forma específica, respetando la escala descrita. "
        "Todas las habitaciones deben ser volúmenes cerrados por muros, "
        "conectados entre sí únicamente mediante puertas. "
    )

    # INSTRUCCIONES DETALLADAS SOBRE MUEBLES Y ESTILO (pensado para U-Net)
    furniture_instructions = (
        "DIBUJO OPTIMIZADO PARA SEGMENTACIÓN CON U-NET: "
        "Fondo completamente BLANCO, sin texturas, sombras ni degradados. "
        "Muros: líneas NEGRAS continuas, grosor uniforme, formando contornos cerrados. "
        "No usar estilos artísticos, ni perspectiva, ni sombreado. "
        "Puertas: huecos en los muros con un arco de 90° en negro, "
        "claramente separados del mobiliario. "
        "Ventanas: segmentos rectos delgados en los muros exteriores, "
        "sin persianas ni elementos decorativos. "
        "No dibujar texto, números ni etiquetas dentro del plano. "
        "Mantener un pequeño espacio visual entre muros y muebles para que "
        "puedan ser diferenciados. "
        "MOBILIARIO (vista en planta, formas simples y a escala aproximada): "
        "CAMA: rectángulo de 1.4x2m con dos cuadrados pequeños (almohadas) y "
        "un rectángulo pequeño (manta). "
        "MESA DE NOCHE: cuadrado de 0.4x0.4m al lado de la cama. "
        "SOFÁ: rectángulo de 0.9x2m con respaldo. "
        "SILLA: cuadrado de 0.4x0.4m con respaldo en L. "
        "MESA DE COMEDOR: rectángulo de 0.8x1.2m o círculo de 1m de diámetro. "
        "MUEBLE DE TV: rectángulo de 0.4x1.5m. "
        "INODORO: óvalo de 0.4x0.7m. "
        "LAVABO: círculo de 0.4m de diámetro. "
        "DUCHA: cuadrado de 0.8x0.8m con rejilla. "
        "BAÑERA: rectángulo de 0.7x1.5m con un extremo redondeado. "
        "ESTUFA: rectángulo de 0.6x0.6m con 4 círculos pequeños (quemadores). "
        "FRIGORÍFICO: rectángulo de 0.6x0.7m. "
        "FREGADERO: rectángulo de 0.5x0.4m con círculo interior. "
        "MESÓN DE COCINA: banda de 0.6m de ancho a lo largo de una pared. "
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
        f"{entrance_text}"
        f"{escaleras_text}"
        f"{rooms_text}"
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
) -> Union[str, List[str]]:
   
  
    validate_floorplan_parameters(metros, pisos, rooms)

    metros_por_piso = metros / max(pisos, 1)

    if size is None:
        size = _calcular_tamano_imagen(metros_por_piso, distrib_coords)
        print(f"Tamaño de imagen calculado automáticamente: {size}")

    if size not in GPT_IMAGE_ALLOWED_SIZES:
        print(
            f"[Aviso] Tamaño '{size}' no es válido para gpt-image-1. "
            "Usando '1024x1024' por defecto."
        )
        size = "1024x1024"

    os.makedirs(output_dir, exist_ok=True)

    client = _get_openai_client()
    generated_files: List[str] = []
    reduced_files: List[str] = []

    try:
        if pisos == 1:
            timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            final_path = os.path.join(output_dir, f"plan_{timestamp}.png")

            final_prompt = build_prompt_text(
                metros,
                pisos,
                distrib_coords,
                prompt_text,
                entrance_index,
                rooms,
                current_floor=1,
            )

            print("Generando plano con prompt:")
            print(final_prompt)

            result = client.images.generate(
                model="gpt-image-1",
                prompt=final_prompt,
                size=size,
                n=1,
                quality="high",  # mejor legibilidad de líneas
            )

            b64 = result.data[0].b64_json
            with open(final_path, "wb") as f:
                f.write(base64.b64decode(b64))

            # Reducir resolución para ML (nearest, 0.5)
            reduced_path = final_path.replace(".png", "_reduced.png")
            reducir_resolucion(final_path, reduced_path, escala=0.5, metodo_remuestreo='nearest')
            print(f"Imagen reducida para ML guardada en: {reduced_path}")

            # Retornar la imagen reducida para ML
            return os.fspath(reduced_path)

        else:
            for floor_num in range(1, pisos + 1):
                timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
                final_path = os.path.join(
                    output_dir, f"plan_{timestamp}_piso{floor_num}.png"
                )

                final_prompt = build_prompt_text(
                    metros,
                    pisos,
                    distrib_coords,
                    prompt_text,
                    entrance_index,
                    rooms,
                    current_floor=floor_num,
                )

                print(f"Generando plano PISO {floor_num} con tamaño: {size}")
                print(f"Prompt: {final_prompt}")

                result = client.images.generate(
                    model="gpt-image-1",
                    prompt=final_prompt,
                    size=size,
                    n=1,
                    quality="high",
                )

                b64 = result.data[0].b64_json
                with open(final_path, "wb") as f:
                    f.write(base64.b64decode(b64))

                # Reducir resolución para ML (nearest, 0.5)
                reduced_path = final_path.replace(".png", "_reduced.png")
                reducir_resolucion(final_path, reduced_path, escala=0.5, metodo_remuestreo='nearest')
                print(f"Imagen reducida para ML guardada en: {reduced_path}")
                reduced_files.append(reduced_path)

                generated_files.append(final_path)

            # Retornar las imágenes reducidas para ML
            return reduced_files

    except Exception as e:
        for file_path in generated_files + reduced_files:
            try:
                if os.path.exists(file_path):
                    os.remove(file_path)
            except Exception:
                pass
        raise RuntimeError(f"Error generando planos: {str(e)}")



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
