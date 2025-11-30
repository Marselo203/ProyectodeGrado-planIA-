# backend/plans/admin.py
from django.contrib import admin

# Compatibilidad: intenta usar GISModelAdmin; si no existe, usa ModelAdmin
try:
    from django.contrib.gis.admin import GISModelAdmin as GeoAdminBase
except Exception:
    GeoAdminBase = admin.ModelAdmin

from .models import (
    Project, Asset, Plan,
    RoomType, DoorType, WindowType,
    Space, Wall, Opening, Furniture,
    Category, Detection, Prompt, Generation,
    Model3D, SpaceMesh, WallMesh, Job
)

@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "client", "created_at")

@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ("kind", "path", "project", "created_at")
    list_filter  = ("kind",)

@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("name", "project", "status", "version", "created_at")
    list_filter  = ("status",)

@admin.register(RoomType)
class RoomTypeAdmin(admin.ModelAdmin):
    list_display = ("code", "name")

@admin.register(DoorType)
class DoorTypeAdmin(admin.ModelAdmin):
    list_display = ("code", "name")

@admin.register(WindowType)
class WindowTypeAdmin(admin.ModelAdmin):
    list_display = ("code", "name")

@admin.register(Space)
class SpaceAdmin(GeoAdminBase):
    list_display = ("name", "plan", "room_type", "area_m2")
    readonly_fields = ("area_m2",)

@admin.register(Wall)
class WallAdmin(GeoAdminBase):
    list_display = ("plan", "thickness_mm", "level")

@admin.register(Opening)
class OpeningAdmin(GeoAdminBase):
    list_display = ("kind", "plan", "wall", "from_space", "to_space")
    list_filter  = ("kind",)

@admin.register(Furniture)
class FurnitureAdmin(GeoAdminBase):
    list_display = ("name", "plan", "space")

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name",)

@admin.register(Detection)
class DetectionAdmin(GeoAdminBase):
    list_display = ("model_name", "model_version", "category", "score", "asset", "plan")
    list_filter  = ("model_name", "category")

@admin.register(Prompt)
class PromptAdmin(admin.ModelAdmin):
    list_display = ("text", "project")

@admin.register(Generation)
class GenerationAdmin(admin.ModelAdmin):
    list_display = ("model_name", "status", "prompt", "created_at")
    list_filter  = ("status",)

@admin.register(Model3D)
class Model3DAdmin(admin.ModelAdmin):
    list_display = ("plan", "path", "lod", "created_at")

@admin.register(SpaceMesh)
class SpaceMeshAdmin(admin.ModelAdmin):
    list_display = ("space", "model3d")

@admin.register(WallMesh)
class WallMeshAdmin(admin.ModelAdmin):
    list_display = ("wall", "model3d")

@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("kind", "status", "plan", "asset", "created_at")
    list_filter  = ("kind", "status")
