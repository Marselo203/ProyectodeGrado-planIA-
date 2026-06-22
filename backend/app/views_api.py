# backend/app/views_api.py
import os, uuid, base64
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.utils.timezone import now

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions, parsers
from rest_framework.permissions import IsAuthenticated

from .models_api import Projects, Assets, Prompts, Generations
from .serializers_api import AssetSerializer

# 🔹 Importamos tu conversor SVG → DXF
from .svg2dxf import svg_floorplan_to_dxf


def _owner_uuid_for(user):
    import uuid as _uuid
    return _uuid.uuid5(_uuid.NAMESPACE_DNS, f"plania-user-{user.id}")


def _save_bytes(rel_path: str, content: bytes) -> str:
    fs = FileSystemStorage(location=settings.MEDIA_ROOT, base_url=settings.MEDIA_URL)
    fs.save(rel_path, ContentFile(content))
    return rel_path  # relative


# ----- /api/assets/list/ -----
class AssetListView(APIView):
    """
    GET /api/assets/list/?project_id=<uuid>&kinds=svg,image
    GET /api/projects/<uuid:project_id>/assets/
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id=None, *args, **kwargs):
        qs = Assets.objects.all().order_by("-created_at")

        pid = project_id or request.query_params.get("project_id")
        if pid:
            qs = qs.filter(project_id=pid)

        kinds = request.query_params.get("kinds")
        if kinds:
            kinds_list = [k.strip() for k in kinds.split(",") if k.strip()]
            qs = qs.filter(kind__in=kinds_list)

        ser = AssetSerializer(qs, many=True)
        return Response(ser.data)


# ----- /api/projects/ -----
class ProjectListCreateView(APIView):
    def get(self, request):
        mine = request.query_params.get("all") not in ("1", "true", "True")
        qs = (
            Projects.objects.filter(created_by=_owner_uuid_for(request.user)).order_by("-created_at")
            if mine
            else Projects.objects.all().order_by("-created_at")
        )
        data = [
            {
                "id": str(p.id),
                "name": p.name,
                "client": p.client,
                "floors": p.floors,
                "created_by": str(p.created_by) if p.created_by else None,
                "created_at": p.created_at,
            }
            for p in qs
        ]
        return Response(data)

    def post(self, request):
        name = (request.data.get("name") or "").strip()
        client = (request.data.get("client") or "").strip() or None
        if not name:
            return Response({"detail": "name requerido"}, status=400)

        # Nº de pisos del proyecto, acotado a 1-3.
        try:
            floors = int(request.data.get("floors") or 1)
        except (TypeError, ValueError):
            floors = 1
        floors = max(1, min(3, floors))

        p = Projects(name=name, client=client, floors=floors, created_by=_owner_uuid_for(request.user))
        p.save()
        return Response(
            {
                "id": str(p.id),
                "name": p.name,
                "client": p.client,
                "floors": p.floors,
                "created_by": str(p.created_by),
            },
            status=201,
        )


# ----- /api/assets/ (PNG) -----
class AssetUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser]

    def post(self, request):
        project_id = request.data.get("project_id")
        file = request.FILES.get("file")
        if not project_id or not file:
            return Response({"detail": "project_id y file son requeridos"}, status=400)
        if file.content_type not in ("image/png",):
            return Response({"detail": "Solo se acepta PNG"}, status=415)

        # guardar
        rel_dir = os.path.join("assets", str(project_id))
        os.makedirs(os.path.join(settings.MEDIA_ROOT, rel_dir), exist_ok=True)
        filename = f"{uuid.uuid4().hex}.png"
        rel_path = os.path.join(rel_dir, filename)
        _save_bytes(rel_path, file.read())

        # dims
        width = height = None
        try:
            from PIL import Image

            with Image.open(os.path.join(settings.MEDIA_ROOT, rel_path)) as im:
                width, height = im.size
        except Exception:
            pass

        asset = Assets(
            project_id=project_id,
            kind="image",
            path=rel_path,
            width_px=width,
            height_px=height,
            metadata={},
        )
        asset.save()
        return Response(
            {
                "id": str(asset.id),
                "project_id": str(project_id),
                "kind": "image",
                "path": settings.MEDIA_URL + rel_path,
                "width_px": width,
                "height_px": height,
            },
            status=201,
        )


# ----- /api/assets/svg/ (guardar SVG editado) -----
class SvgSaveView(APIView):
    """
    POST /api/assets/svg/
    body JSON: { "project_id": "<uuid>", "svg": "<contenido svg>", "asset_id": "<uuid opcional>" }

    Si se envía asset_id (el SVG que se está editando) se SOBREESCRIBE ese
    archivo en disco, manteniendo el mismo asset/plan/URL. Si no, se crea un
    nuevo asset SVG en el proyecto.
    """
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [parsers.JSONParser, parsers.FormParser, parsers.MultiPartParser]

    def post(self, request):
        project_id = request.data.get("project_id")
        svg = request.data.get("svg")
        asset_id = request.data.get("asset_id")

        if not project_id or not svg:
            return Response({"detail": "project_id y svg son requeridos"}, status=400)
        if "<svg" not in svg:
            return Response({"detail": "Contenido SVG inválido"}, status=400)

        # Guardar SOBRE el asset existente que se está editando.
        if asset_id:
            try:
                asset = Assets.objects.get(id=asset_id, kind="svg")
            except Assets.DoesNotExist:
                asset = None
            if asset is not None:
                abs_path = os.path.join(settings.MEDIA_ROOT, asset.path)
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                with open(abs_path, "w", encoding="utf-8") as f:
                    f.write(svg)
                return Response(
                    {
                        "id": str(asset.id),
                        "project_id": str(asset.project_id),
                        "kind": "svg",
                        "path": settings.MEDIA_URL + asset.path,
                        "updated": True,
                    },
                    status=200,
                )

        # Crear un nuevo asset SVG (plano dibujado desde cero o asset no hallado).
        rel_dir = os.path.join("assets", str(project_id))
        os.makedirs(os.path.join(settings.MEDIA_ROOT, rel_dir), exist_ok=True)
        filename = f"{uuid.uuid4().hex}.svg"
        rel_path = os.path.join(rel_dir, filename)
        _save_bytes(rel_path, svg.encode("utf-8"))

        asset = Assets(
            project_id=project_id,
            kind="svg",
            path=rel_path,
            metadata={"source": "editor"},
        )
        asset.save()
        return Response(
            {
                "id": str(asset.id),
                "project_id": str(project_id),
                "kind": "svg",
                "path": settings.MEDIA_URL + rel_path,
                "updated": False,
            },
            status=201,
        )


# ----- /api/prompts/ -----
class PromptCreateView(APIView):
    def post(self, request):
        project_id = request.data.get("project_id")
        text = (request.data.get("text") or "").strip()
        params = request.data.get("params") or {}
        if not project_id or not text:
            return Response({"detail": "project_id y text son requeridos"}, status=400)
        pr = Prompts(project_id=project_id, text=text, params=params)
        pr.save()
        return Response(
            {
                "id": str(pr.id),
                "project_id": str(pr.project_id),
                "text": pr.text,
                "params": pr.params,
            },
            status=201,
        )


# ----- /api/generations/ -----
class GenerationCreateView(APIView):
    def post(self, request):
        prompt_id = request.data.get("prompt_id")
        model_name = request.data.get("model_name") or "gpt-image-1"
        if not prompt_id:
            return Response({"detail": "prompt_id requerido"}, status=400)

        try:
            prompt = Prompts.objects.get(id=prompt_id)
        except Prompts.DoesNotExist:
            return Response({"detail": "prompt no existe"}, status=404)

        gen = Generations(prompt_id=prompt_id, model_name=model_name, status="running")
        gen.save()

        try:
            rel_path = run_openai_image(prompt, model_name)  # genera PNG con OpenAI
            out_asset = Assets(
                project_id=prompt.project_id,
                kind="image",
                path=rel_path,
                metadata={"source": "openai", "prompt_id": str(prompt.id)},
            )
            out_asset.save()

            gen.status = "succeeded"
            gen.output_asset_id = out_asset.id
            gen.finished_at = now()
            gen.logs = f"ok:{model_name}"
            gen.save()
            return Response(
                {
                    "id": str(gen.id),
                    "prompt": str(prompt.id),
                    "status": gen.status,
                    "output_asset": str(out_asset.id),
                    "path": settings.MEDIA_URL + rel_path,
                },
                status=201,
            )
        except Exception as e:
            gen.status = "failed"
            gen.logs = f"error: {e}"
            gen.finished_at = now()
            gen.save()
            return Response({"detail": f"{e}"}, status=500)


def run_openai_image(prompt_obj: Prompts, model_name: str = "gpt-image-1") -> str:
    from openai import OpenAI

    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

    text = prompt_obj.text
    params = prompt_obj.params or {}
    size = params.get("size", "1024x1024")
    distribution_asset_id = params.get("distribution_asset_id")

    rel_dir = os.path.join("generations", str(prompt_obj.project_id))
    os.makedirs(os.path.join(settings.MEDIA_ROOT, rel_dir), exist_ok=True)
    filename = f"{uuid.uuid4().hex}.png"
    rel_path = os.path.join(rel_dir, filename)

    if distribution_asset_id:
        dist = Assets.objects.get(id=distribution_asset_id)
        with open(os.path.join(settings.MEDIA_ROOT, dist.path), "rb") as f:
            result = client.images.edits(model=model_name, prompt=text, image=f, size=size)
    else:
        result = client.images.generate(model=model_name, prompt=text, size=size)

    b64 = result.data[0].b64_json
    png_bytes = base64.b64decode(b64)
    _save_bytes(rel_path, png_bytes)
    return rel_path


# ----- /api/dxf/export/ -----
class DXFExportView(APIView):
    """
    POST /api/dxf/export/
    body: { "asset_id": "<uuid del asset svg>" }

    Toma el SVG del asset, lo convierte a DXF usando svg_floorplan_to_dxf
    y devuelve JSON con la URL de descarga para que el front lo baje.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        asset_id = request.data.get("asset_id")
        if not asset_id:
            return Response({"error": "asset_id es requerido."}, status=400)

        # Buscar el asset
        try:
            asset = Assets.objects.select_related("project").get(id=asset_id)
        except Assets.DoesNotExist:
            return Response({"error": "El asset no existe."}, status=404)

        # Seguridad básica: que el proyecto sea del usuario actual (si está seteado)
        project = asset.project
        if project and project.created_by and project.created_by != _owner_uuid_for(request.user):
            return Response({"error": "No tienes permiso para exportar este plano."}, status=403)

        # Debe ser un SVG
        if asset.kind != "svg":
            return Response({"error": "Solo se pueden exportar assets de tipo SVG a DXF."}, status=400)

        # Ruta absoluta al SVG
        svg_rel = asset.path
        svg_abs = os.path.join(settings.MEDIA_ROOT, svg_rel)
        if not os.path.exists(svg_abs):
            return Response({"error": "No se encontró el archivo SVG en el servidor."}, status=404)

        # Construir ruta destino DXF (misma carpeta, mismo nombre, extensión .dxf)
        base, _ext = os.path.splitext(svg_rel)
        dxf_rel = base + ".dxf"
        dxf_abs = os.path.join(settings.MEDIA_ROOT, dxf_rel)
        os.makedirs(os.path.dirname(dxf_abs), exist_ok=True)

        try:
            # Conversión usando tu función
            svg_floorplan_to_dxf(svg_abs, dxf_abs, scale=1.0, flip_y=True, path_sample_base=96)
        except Exception as e:
            return Response(
                {"error": f"No se pudo convertir el SVG a DXF: {e}"},
                status=500,
            )

        # Armar URL pública para el front
        dxf_url = settings.MEDIA_URL + dxf_rel.replace("\\", "/")
        filename = os.path.basename(dxf_rel)

        return Response(
            {
                "ok": True,
                "dxf_url": dxf_url,
                "filename": filename,
            },
            status=200,
        )
