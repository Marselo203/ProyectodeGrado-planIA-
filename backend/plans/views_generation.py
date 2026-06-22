# backend/plans/views_generation.py
import os
import json
import logging
import shutil
import glob

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db import connection
from django.utils import timezone

from rest_framework.decorators import api_view, permission_classes, parser_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import JSONParser, MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework import status

logger = logging.getLogger(__name__)

# ========= Modelos (ORM si existen; si no, usamos SQL crudo) =========
try:
    from app.models_api import Prompt, Generation, Project, Asset, Plan  # si los tienes aquí
except Exception:
    try:
        from plans.models import Prompt, Generation, Project, Asset, Plan  # o aquí
    except Exception:
        Prompt = Generation = Plan = None
        from plans.models import Project, Asset  # estos sí existen

# ========= Extracción de vértices (OpenCV) =========
try:
    from .plania_ml.plania_analisis_ml.utils.shape_extract import extract_polygon_coords
except Exception:
    def extract_polygon_coords(_path, simplify_factor=0.02):
        return []  # fallback si no está OpenCV

# ========= Generación de imagen con OpenAI =========
_generate_import_ok = False
try:
    from plans.services.generate_floorplan import generate_floorplan_image
    _generate_import_ok = True
except Exception:
    try:
        from .services.generate_floorplan import generate_floorplan_image
        _generate_import_ok = True
    except Exception:
        _generate_import_ok = False

# ========= Vectorización / SVG =========
# Ajusta el path al módulo si es distinto en tu repo
try:
    from plans.plania_ml.plania_analisis_ml.export_predictions import process_floorplan_and_store
except Exception:
    from .plania_ml.plania_analisis_ml.export_predictions import process_floorplan_and_store

# Ruta del checkpoint (ajusta si es necesario)
FLOORTRANS_MODEL_PATH = getattr(
    settings, "FLOORTRANS_MODEL_PATH",
    os.path.join(getattr(settings, "BASE_DIR", "/app"), "checkpoints", "model_best_val_loss_var.pth")
)

# ========= Utils de paths =========
def _abs_media_path(stored_path) -> str:
    stored_path = os.fspath(stored_path)
    media_root  = os.fspath(settings.MEDIA_ROOT)
    if os.path.isabs(stored_path):
        return stored_path
    return os.path.join(media_root, stored_path)

def _resolve_distribution_path_from_asset(asset_id: str) -> str:
    asset = Asset.objects.get(id=asset_id)
    abs_path = _abs_media_path(asset.path)
    if not os.path.exists(abs_path):
        raise FileNotFoundError(f"No existe el archivo del asset {asset_id} en: {abs_path}")
    return abs_path

def _media_url_from_abs(abs_path) -> str:
    abs_path  = os.fspath(abs_path)
    media_root = os.fspath(settings.MEDIA_ROOT)
    media_url  = (getattr(settings, "MEDIA_URL", "/media/") or "/media/")
    abs_norm   = os.path.normpath(abs_path)
    root_norm  = os.path.normpath(media_root)
    try:
        rel = os.path.relpath(abs_norm, root_norm)
    except ValueError:
        rel = os.path.basename(abs_norm)
    rel = rel.replace("\\", "/").lstrip("/")
    return media_url.rstrip("/") + "/" + rel

# ========= Mapeo de errores del proveedor a HTTP (OpenAI) =========
def _openai_error_to_http(e):
    msg = str(e)
    code = None
    try:
        resp = getattr(e, "response", None)
        if resp is not None:
            j = resp.json()
            code = (j.get("error") or {}).get("code") or j.get("code")
            msg = (j.get("error") or {}).get("message", msg)
    except Exception:
        pass
    if code == "billing_hard_limit_reached":
        return 402, "OpenAI: límite de facturación alcanzado. Agrega crédito o cambia de cuenta."
    if code in ("rate_limit_exceeded", "rate_limit"):
        return 429, "OpenAI: límite de velocidad excedido. Intenta más tarde."
    return 502, f"Error del proveedor: {msg}"

# ========= Helper: encontrar SVG más reciente en carpeta =========
def _find_latest_svg(directory: str) -> str | None:
    directory = os.fspath(directory)
    if not os.path.isdir(directory):
        return None
    svgs = [os.path.join(directory, f) for f in os.listdir(directory) if f.lower().endswith(".svg")]
    if not svgs:
        return None
    svgs.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return svgs[0]

# ========= Ruta de Unity para exportar SVGs =========
UNITY_RESOURCES_PATH = r"C:\Users\braya\PLANIA\plania\Assets\Resources"

def _copy_svg_to_unity_resources(svg_source_path: str) -> str | None:
    """
    Copia el SVG generado a la carpeta de Unity Assets/Resources con un nombre
    secuencial: Plano1.svg, Plano2.svg, etc.
    Retorna la ruta destino si tuvo éxito, None si falló.
    """
    try:
        # Verificar si la ruta de Unity existe
        if not os.path.exists(UNITY_RESOURCES_PATH):
            logger.warning("La ruta de Unity no existe: %s", UNITY_RESOURCES_PATH)
            return None
        
        # Buscar el siguiente número disponible
        existing_plans = glob.glob(os.path.join(UNITY_RESOURCES_PATH, "Plano*.svg"))
        next_number = 1
        
        if existing_plans:
            # Extraer los números de los archivos existentes
            numbers = []
            for plan_path in existing_plans:
                basename = os.path.basename(plan_path)
                # Extraer número de "PlanoXX.svg"
                try:
                    num_str = basename.replace("Plano", "").replace(".svg", "")
                    numbers.append(int(num_str))
                except ValueError:
                    continue
            if numbers:
                next_number = max(numbers) + 1
        
        # Crear el nombre del archivo destino
        dest_filename = f"Plano{next_number}.svg"
        dest_path = os.path.join(UNITY_RESOURCES_PATH, dest_filename)
        
        # Copiar el archivo
        shutil.copy2(svg_source_path, dest_path)
        logger.info("SVG copiado a Unity Resources: %s -> %s", svg_source_path, dest_path)
        
        return dest_path
    except Exception as e:
        logger.error("Error copiando SVG a Unity Resources: %s", e)
        return None


def _duplicate_floor_svg(project, src_svg_abs, image_asset_id, floor, total_floors):
    """
    Duplica el SVG del piso 1 como un nuevo piso del proyecto: copia el MISMO
    plano (sin regenerar la imagen, para no introducir inconsistencias
    estructurales), crea Asset(svg) + Plan etiquetados 'Piso N' y lo copia a Unity.
    Devuelve un dict con la info del piso duplicado.
    """
    src_svg_abs = os.fspath(src_svg_abs)
    base_dir = os.path.dirname(src_svg_abs)
    root, ext = os.path.splitext(os.path.basename(src_svg_abs))
    dst_abs = os.path.join(base_dir, f"{root}_piso{floor}{ext}")
    shutil.copy2(src_svg_abs, dst_abs)

    try:
        rel = os.path.relpath(dst_abs, os.fspath(settings.MEDIA_ROOT))
    except ValueError:
        rel = os.path.basename(dst_abs)
    rel = rel.replace("\\", "/")

    svg_asset = Asset.objects.create(
        project_id=project.id,
        kind="svg",
        path=rel,
        metadata={
            "source_image_asset_id": str(image_asset_id),
            "generator": "FloorTrans",
            "floor": floor,
            "total_floors": total_floors,
            "name": f"Piso {floor}",
            "duplicated_from_floor": 1,
        },
    )

    plan_id = None
    if Plan:
        plan_obj = Plan.objects.create(
            project_id=project.id,
            name=f"Piso {floor}",
            base_asset_id=svg_asset.id,
            status="analyzed",
            metadata={"floor": floor, "svg_asset_id": str(svg_asset.id), "duplicated_from_floor": 1},
        )
        plan_id = str(plan_obj.id)

    _copy_svg_to_unity_resources(dst_abs)

    return {
        "floor": floor,
        "svg_asset_id": str(svg_asset.id),
        "svg_url": _media_url_from_abs(dst_abs),
        "plan_id": plan_id,
    }


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def start_generation(request):
    """
    A) JSON:
       {
         "project_id": "UUID",
         "text": "prompt",
         "params": {"area_m2": 100, "floors": 1},
         "distribution_asset_id": "UUID"
       }
    B) multipart/form-data:
       - project_id, (text o prompt), metros, pisos, distribution_image (file)
    """
    try:
        logger.info("start_generation content_type=%s", request.content_type)
        logger.info("start_generation DATA=%s", dict(request.data))
        logger.info("start_generation FILES=%s", list(getattr(request, "FILES", {}).keys()))

        data = request.data
        files = request.FILES

        # --- Normalización ---
        project_id = data.get("project_id")
        text = (data.get("text") or data.get("prompt") or "").strip()

        raw_params = data.get("params")
        if isinstance(raw_params, str):
            try:
                params = json.loads(raw_params)
            except Exception:
                params = {}
        else:
            params = raw_params or {}

        try:
            area_m2 = float(params.get("area_m2")) if "area_m2" in (params or {}) else float(data.get("metros", 0))
        except Exception:
            area_m2 = 0.0
        try:
            floors = int(params.get("floors")) if "floors" in (params or {}) else int(data.get("pisos", 0))
        except Exception:
            floors = 0

        # Piso actual que se está generando (1..floors). Sirve para segmentar el
        # proyecto en un SVG por piso.
        try:
            current_floor = int(params.get("floor") or 1)
        except Exception:
            current_floor = 1
        current_floor = max(1, current_floor)

        dist_asset_id = data.get("distribution_asset_id")
        dist_file = files.get("distribution_image")

        # --- Validaciones ---
        missing = []
        if not project_id: missing.append("project_id")
        if not text: missing.append("text/prompt")
        if not (area_m2 and area_m2 > 0): missing.append("area_m2/metros")
        if not (floors and floors > 0): missing.append("floors/pisos")
        if not dist_asset_id and not dist_file: missing.append("distribution_asset_id o distribution_image")
        if missing:
            return Response({"ok": False, "error": f"Faltan campos: {', '.join(missing)}"},
                            status=status.HTTP_400_BAD_REQUEST)

        # Proyecto existe
        try:
            project = Project.objects.get(id=project_id)
        except ObjectDoesNotExist:
            return Response({"ok": False, "error": "Proyecto no encontrado."}, status=status.HTTP_404_NOT_FOUND)

        # Ruta del PNG de distribución
        if dist_asset_id:
            dist_path = _resolve_distribution_path_from_asset(dist_asset_id)
        else:
            upload_dir = os.path.join(settings.MEDIA_ROOT, "projects", str(project_id), "uploads")
            os.makedirs(upload_dir, exist_ok=True)
            fname = f"distribution_{os.path.basename(dist_file.name)}"
            dist_path = os.path.join(upload_dir, fname)
            with open(dist_path, "wb") as f:
                for chunk in dist_file.chunks():
                    f.write(chunk)
        dist_path = os.fspath(dist_path)

        # === 1) EXTRAER COORDENADAS DE LA DISTRIBUCIÓN ===
        coords = []
        try:
            coords = extract_polygon_coords(dist_path) or []
        except Exception as e:
            logger.warning("No se pudieron extraer vértices de %s: %s", dist_path, e)

        # === 1.5) Guardar PROMPT con params y coords ===
        params_payload = {
            "area_m2": area_m2,
            "floors": floors,
            "distribution": {"asset_id": dist_asset_id, "coords_px": coords},
        }
        if Prompt:
            prompt_obj = Prompt.objects.create(project_id=project.id, text=text, params=params_payload)
            prompt_id = str(prompt_obj.id)
        else:
            with connection.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO prompts (id, project_id, text, params)
                    VALUES (uuid_generate_v4(), %s, %s, %s::jsonb)
                    RETURNING id
                    """,
                    [str(project.id), text, json.dumps(params_payload)],
                )
                prompt_id = cur.fetchone()[0]

        # === 2) GENERAR IMAGEN CON OPENAI (gpt-image-1) ===
        if not _generate_import_ok:
            return Response(
                {"ok": False, "error": "generate_floorplan_image no está disponible. Verifica services/generate_floorplan.py"},
                status=status.HTTP_501_NOT_IMPLEMENTED,
            )

        gen_dir = os.path.join(settings.MEDIA_ROOT, "generations")
        os.makedirs(gen_dir, exist_ok=True)

        try:
            img_path = generate_floorplan_image(
                metros=area_m2,
                pisos=floors,
                distrib_coords=coords,
                prompt_text=text,
                output_dir=gen_dir,
                # size=None => el lienzo (cuadrado/vertical/apaisado) se elige
                # según la forma del lote para que el plano quepa COMPLETO.
                size=None,
                entrance_index=params.get("entrance_index"),
                rooms=params.get("rooms"),
                current_floor=current_floor,
            )
        except Exception as e:
            logger.exception("Proveedor de imágenes falló")
            status_code, err_msg = _openai_error_to_http(e)
            return Response({"ok": False, "error": err_msg}, status=status_code)

        img_path = os.fspath(img_path)
        image_url = _media_url_from_abs(img_path)

        # Registrar el PNG generado como Asset(image)
        try:
            rel_img_path = os.path.relpath(os.fspath(img_path), os.fspath(settings.MEDIA_ROOT))
        except ValueError:
            rel_img_path = os.path.basename(os.fspath(img_path))

        image_asset = Asset.objects.create(
            project_id=project.id,
            kind="image",
            path=rel_img_path.replace("\\", "/"),
            metadata={
                "role": "generated_plan",
                "distribution_asset_id": dist_asset_id,
                "source": "openai_gpt_image_1_5",
            },
        )

        # === 2.5) Guardar GENERATION con el asset de imagen ===
        model_name = "openai:gpt-image-1.5"
        status_str = "succeeded"
        logs = "image generated"

        if Generation:
            gen_obj = Generation.objects.create(
                prompt_id=prompt_id,
                model_name=model_name,
                seed=None,
                status=status_str,
                output_asset_id=image_asset.id,  # FK correcta
                output_plan=None,
                logs=logs,
                created_at=timezone.now(),
                finished_at=timezone.now(),
            )
            generation_id = str(gen_obj.id)
        else:
            with connection.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO generations
                    (id, prompt_id, model_name, seed, status, output_asset, output_plan, logs, created_at, finished_at)
                    VALUES (uuid_generate_v4(), %s, %s, NULL, %s, %s, NULL, %s, now(), now())
                    RETURNING id
                    """,
                    [prompt_id, model_name, status_str, str(image_asset.id), logs],
                )
                generation_id = cur.fetchone()[0]

        # === 3) VECTORIZAR (FloorTrans) y CREAR SVG + PLAN ===
        # Carpetas de salida para SVGs
        plan_exports_dir = os.path.join(settings.MEDIA_ROOT, "plan_exports")
        os.makedirs(plan_exports_dir, exist_ok=True)

        if not os.path.exists(FLOORTRANS_MODEL_PATH):
            return Response(
                {"ok": False, "error": f"No se encontró el modelo en {FLOORTRANS_MODEL_PATH}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            vt_result = process_floorplan_and_store(
                image_file_path=img_path,
                project_id=project.id,
                project_name=project.name,
                client_name=project.client or "",
                created_by_user_id=getattr(request.user, "id", None),
                plan_name=f"Plano {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}",
                model_path=FLOORTRANS_MODEL_PATH,
                thresh=0.30,
                output_dir=plan_exports_dir,
                svg_export_type="rv",
            )
        except Exception as e:
            logger.exception("Error en vectorización (process_floorplan_and_store)")
            return Response({"ok": False, "error": f"Vectorización falló: {e}"}, status=500)

        # Intentar tomar la ruta del SVG que devuelve la función
        svg_abs_path = None
        if isinstance(vt_result, dict):
            for k in ("svg_path", "svg_file", "output_svg", "svg_abs_path"):
                if vt_result.get(k) and os.path.exists(os.fspath(vt_result[k])):
                    svg_abs_path = os.fspath(vt_result[k]); break
        if not svg_abs_path:
            # fallback: buscar el SVG más reciente en la carpeta de exportación
            svg_abs_path = _find_latest_svg(plan_exports_dir)
        if not svg_abs_path or not os.path.exists(svg_abs_path):
            return Response({"ok": False, "error": "No se encontró el SVG generado."}, status=500)

        # Registrar Asset(svg) y Plan — usar los ya creados por process_floorplan_and_store
        plan_id = None
        svg_asset_id_str = None
        if isinstance(vt_result, dict):
            plan_id = vt_result.get("plan_id")
            svg_asset_id_str = vt_result.get("svg_asset_id")

        svg_url = _media_url_from_abs(svg_abs_path)
        
        # Copiar el SVG a la carpeta de Unity Assets/Resources
        unity_svg_path = _copy_svg_to_unity_resources(svg_abs_path)
        if unity_svg_path:
            logger.info("SVG exportado a Unity: %s", unity_svg_path)

        # Solo crear Plan/Asset si process_floorplan_and_store no los creo
        if not plan_id:
            try:
                rel_svg_path = os.path.relpath(os.fspath(svg_abs_path), os.fspath(settings.MEDIA_ROOT))
            except ValueError:
                rel_svg_path = os.path.basename(os.fspath(svg_abs_path))

            svg_asset = Asset.objects.create(
                project_id=project.id,
                kind="svg",
                path=rel_svg_path.replace("\\", "/"),
                metadata={
                    "source_image_asset_id": str(image_asset.id),
                    "generator": "FloorTrans",
                },
            )
            svg_asset_id_str = str(svg_asset.id)

            if Plan:
                plan_obj = Plan.objects.create(
                    project_id=project.id,
                    name=f"Plano generado {timezone.now().strftime('%Y-%m-%d %H:%M')}",
                    base_asset_id=svg_asset.id,
                    status="analyzed",
                    metadata={
                        "prompt_id": str(prompt_id),
                        "image_asset_id": str(image_asset.id),
                        "svg_asset_id": str(svg_asset.id),
                    },
                )
                plan_id = str(plan_obj.id)
                Generation.objects.filter(id=generation_id).update(output_plan_id=plan_id)
            else:
                with connection.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO plans (id, project_id, name, base_asset_id, status, metadata)
                        VALUES (uuid_generate_v4(), %s, %s, %s, 'analyzed', %s::jsonb)
                        RETURNING id
                        """,
                        [
                            str(project.id),
                            f"Plano generado {timezone.now().strftime('%Y-%m-%d %H:%M')}",
                            str(svg_asset.id),
                            json.dumps({
                                "prompt_id": str(prompt_id),
                                "image_asset_id": str(image_asset.id),
                                "svg_asset_id": str(svg_asset.id),
                            }),
                        ],
                    )
                    plan_id = cur.fetchone()[0]
                with connection.cursor() as cur:
                    cur.execute("UPDATE generations SET output_plan=%s WHERE id=%s", [str(plan_id), str(generation_id)])

        # Etiquetar el piso en el asset SVG (y su nombre) para segmentar el
        # proyecto por piso y mostrarlo en la barra lateral del frontend.
        if svg_asset_id_str:
            try:
                _svg_asset = Asset.objects.get(id=svg_asset_id_str)
                _svg_asset.metadata = {
                    **(_svg_asset.metadata or {}),
                    "floor": current_floor,
                    "total_floors": floors,
                    "name": f"Piso {current_floor}",
                }
                _svg_asset.save(update_fields=["metadata"])
            except Exception:
                logger.warning("No se pudo etiquetar el piso del asset SVG", exc_info=True)

        # Duplicar el plano del piso 1 para los pisos superiores (misma estructura,
        # SIN regenerar la imagen: evita inconsistencias estructurales entre pisos).
        extra_floors = []
        if floors and floors > 1 and svg_abs_path and os.path.exists(svg_abs_path):
            for f_num in range(2, floors + 1):
                try:
                    extra_floors.append(
                        _duplicate_floor_svg(project, svg_abs_path, image_asset.id, f_num, floors)
                    )
                except Exception:
                    logger.exception("No se pudo duplicar el piso %s", f_num)

        return Response(
            {
                "ok": True,
                "message": "SVG generado y plan creado correctamente.",
                "floor": current_floor,
                "floors_total": floors,
                "extra_floors": extra_floors,
                "prompt_id": str(prompt_id),
                "generation_id": str(generation_id),
                "image_asset_id": str(image_asset.id),
                "image_url": image_url,
                "svg_asset_id": str(svg_asset_id_str),
                "svg_url": svg_url,
                "plan_id": str(plan_id),
                "echo": {
                    "project_id": str(project.id),
                    "coords_len": len(coords),
                    "distribution_path": dist_path,
                },
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.exception("Error en start_generation")
        return Response({"ok": False, "error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser]) # Solo acepta archivos
def import_and_vectorize_plan(request):
    """
    Nuevo endpoint para importar un PNG, vectorizarlo a SVG y crear los assets correspondientes.
    Recibe:
    - project_id (UUID)
    - plan_image (File) -> el archivo PNG
    """
    try:
        data = request.data
        files = request.FILES
        logger.info("import_and_vectorize_plan DATA=%s", dict(data))

        project_id = data.get("project_id")
        plan_image_file = files.get("plan_image")

        # --- 1. Validaciones ---
        if not project_id:
            return Response({"ok": False, "error": "Falta el campo 'project_id'"}, status=status.HTTP_400_BAD_REQUEST)
        if not plan_image_file:
            return Response({"ok": False, "error": "Falta el archivo 'plan_image'"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            project = Project.objects.get(id=project_id)
        except ObjectDoesNotExist:
            return Response({"ok": False, "error": "Proyecto no encontrado."}, status=status.HTTP_404_NOT_FOUND)
            
        if not plan_image_file.name.lower().endswith(".png"):
            return Response({"ok": False, "error": "El archivo debe ser de tipo PNG."}, status=status.HTTP_400_BAD_REQUEST)

        # --- 2. Guardar el PNG subido como un Asset ---
        # Crear un nombre de archivo único para evitar colisiones
        timestamp = timezone.now().strftime("%Y%m%d_%H%M%S")
        file_name = f"imported_plan_{timestamp}.png"
        
        # Crear el Asset en la base de datos
        imported_png_asset = Asset.objects.create(
            project=project,
            kind="image",
            path=f"projects/{project_id}/imports/{file_name}", # Ruta relativa donde se guardará
            metadata={"role": "imported_plan_for_vectorization", "original_filename": plan_image_file.name}
        )

        # Guardar el archivo físico en el disco
        png_abs_path = _abs_media_path(imported_png_asset.path)
        os.makedirs(os.path.dirname(png_abs_path), exist_ok=True)
        with open(png_abs_path, "wb+") as destination:
            for chunk in plan_image_file.chunks():
                destination.write(chunk)

        # --- 3. Vectorizar el PNG usando la función existente ---
        plan_exports_dir = os.path.join(settings.MEDIA_ROOT, "plan_exports")
        os.makedirs(plan_exports_dir, exist_ok=True)

        try:
            vectorization_result = process_floorplan_and_store(
                image_file_path=png_abs_path,
                project_id=project.id,
                project_name=project.name,
                plan_name=f"Plano importado {timestamp}",
                model_path=FLOORTRANS_MODEL_PATH,
                output_dir=plan_exports_dir,
                svg_export_type="rv",
            )
        except Exception as e:
            logger.exception("Fallo en la vectorización durante la importación")
            # Si falla, eliminamos el asset del PNG que creamos para no dejar basura
            imported_png_asset.delete()
            return Response({"ok": False, "error": f"La vectorización falló: {e}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        svg_abs_path = _find_latest_svg(plan_exports_dir)
        if not svg_abs_path:
            imported_png_asset.delete()
            return Response({"ok": False, "error": "La vectorización no produjo un archivo SVG."}, status=500)

        # --- 4. Usar el plan y asset ya creados por process_floorplan_and_store ---
        # process_floorplan_and_store ya crea Plan + Asset(svg) internamente
        plan_id = None
        svg_asset_id = None
        if isinstance(vectorization_result, dict):
            plan_id = vectorization_result.get("plan_id")
            svg_asset_id = vectorization_result.get("svg_asset_id")

        # Copiar el SVG a la carpeta de Unity Assets/Resources
        unity_svg_path = _copy_svg_to_unity_resources(svg_abs_path)
        if unity_svg_path:
            logger.info("SVG importado exportado a Unity: %s", unity_svg_path)

        # Si no se obtuvo plan_id del resultado (fallback), crear uno
        if not plan_id:
            rel_svg_path = os.path.relpath(svg_abs_path, settings.MEDIA_ROOT).replace("\\", "/")
            svg_asset = Asset.objects.create(
                project=project,
                kind="svg",
                path=rel_svg_path,
                metadata={"source_image_asset_id": str(imported_png_asset.id), "generator": "FloorTrans_Import"}
            )
            svg_asset_id = str(svg_asset.id)

            plan_name = f"Plano importado {timezone.now().strftime('%Y-%m-%d %H:%M')}"
            if Plan:
                plan_obj = Plan.objects.create(
                    project=project,
                    name=plan_name,
                    base_asset=svg_asset,
                    status="imported",
                    metadata={"svg_asset_id": str(svg_asset.id)}
                )
                plan_id = str(plan_obj.id)
            else:
                with connection.cursor() as cur:
                    cur.execute(
                        "INSERT INTO plans (id, project_id, name, base_asset_id, status, metadata) VALUES (uuid_generate_v4(), %s, %s, %s, 'imported', %s::jsonb) RETURNING id",
                        [str(project.id), plan_name, str(svg_asset.id), json.dumps({"svg_asset_id": str(svg_asset.id)})]
                    )
                    plan_id = cur.fetchone()[0]

        return Response({
            "ok": True,
            "message": "Plano importado y vectorizado correctamente.",
            "svg_asset_id": str(svg_asset_id),
            "svg_url": _media_url_from_abs(svg_abs_path),
            "plan_id": str(plan_id)
        }, status=status.HTTP_201_CREATED)

    except Exception as e:
        logger.exception("Error catastrófico en import_and_vectorize_plan")
        return Response({"ok": False, "error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
