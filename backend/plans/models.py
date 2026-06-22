#backend/plans/models.py
import uuid
from django.contrib.gis.db import models
from django.contrib.postgres.fields import ArrayField


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.TextField()
    client = models.TextField(blank=True, null=True)
    created_by = models.UUIDField(blank=True, null=True)
    # Nº de pisos del proyecto (1-3). Cada piso se genera como un SVG aparte.
    floors = models.IntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "projects"


class Asset(models.Model):
    KIND_CHOICES = (
        ("image", "image"),
        ("svg", "svg"),
        ("dxf", "dxf"),
        ("json", "json"),
    )
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="assets")
    kind = models.TextField(choices=KIND_CHOICES, blank=True, null=True)
    path = models.TextField()
    width_px = models.IntegerField(blank=True, null=True)
    height_px = models.IntegerField(blank=True, null=True)
    dpi = models.IntegerField(blank=True, null=True)
    checksum = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "assets"


class Plan(models.Model):
    STATUS_CHOICES = (
        ("draft", "draft"),
        ("analyzed", "analyzed"),
        ("approved", "approved"),
    )
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="plans")
    name = models.TextField()
    base_asset = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True)
    version = models.IntegerField(default=1)
    scale_m_per_px = models.DecimalField(max_digits=18, decimal_places=6, blank=True, null=True)
    origin = models.PointField(srid=0, blank=True, null=True)
    rotation_deg = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    status = models.TextField(choices=STATUS_CHOICES, default="draft")
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "plans"


class RoomType(models.Model):
    id = models.AutoField(primary_key=True)
    code = models.TextField(unique=True)
    name = models.TextField()

    class Meta:
        db_table = "room_types"


class DoorType(models.Model):
    id = models.AutoField(primary_key=True)
    code = models.TextField(unique=True)
    name = models.TextField()

    class Meta:
        db_table = "door_types"


class WindowType(models.Model):
    id = models.AutoField(primary_key=True)
    code = models.TextField(unique=True)
    name = models.TextField()

    class Meta:
        db_table = "window_types"


class Space(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="spaces")
    room_type = models.ForeignKey(RoomType, on_delete=models.SET_NULL, null=True, blank=True)
    name = models.TextField(blank=True, null=True)
    level = models.IntegerField(default=0)
    height_m = models.DecimalField(max_digits=10, decimal_places=3, blank=True, null=True)
    geom = models.PolygonField(srid=0)
    # area_m2: se convierte a GENERATED ALWAYS en la migración
    area_m2 = models.DecimalField(max_digits=24, decimal_places=6, blank=True, null=True)

    class Meta:
        db_table = "spaces"


class Wall(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="walls")
    thickness_mm = models.IntegerField()
    level = models.IntegerField(default=0)
    geom = models.LineStringField(srid=0)

    class Meta:
        db_table = "walls"


class Opening(models.Model):
    KIND_CHOICES = (("door", "door"), ("window", "window"))
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="openings")
    wall = models.ForeignKey(Wall, on_delete=models.SET_NULL, null=True, blank=True, related_name="openings")
    kind = models.TextField(choices=KIND_CHOICES)
    door_type = models.ForeignKey(DoorType, on_delete=models.SET_NULL, null=True, blank=True)
    window_type = models.ForeignKey(WindowType, on_delete=models.SET_NULL, null=True, blank=True)
    width_mm = models.IntegerField(blank=True, null=True)
    height_mm = models.IntegerField(blank=True, null=True)
    swing_dir = models.TextField(blank=True, null=True)
    from_space = models.ForeignKey(Space, on_delete=models.SET_NULL, null=True, blank=True, related_name="openings_from")
    to_space = models.ForeignKey(Space, on_delete=models.SET_NULL, null=True, blank=True, related_name="openings_to")
    geom = models.LineStringField(srid=0)

    class Meta:
        db_table = "openings"


class Furniture(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="furniture")
    space = models.ForeignKey(Space, on_delete=models.SET_NULL, null=True, blank=True, related_name="furniture")
    name = models.TextField(blank=True, null=True)
    geom = models.GeometryField(srid=0)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "furniture"


class Category(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.TextField(unique=True)

    class Meta:
        db_table = "categories"


class Detection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="detections")
    plan = models.ForeignKey(Plan, on_delete=models.SET_NULL, null=True, blank=True, related_name="detections")
    model_name = models.TextField(blank=True, null=True)
    model_version = models.TextField(blank=True, null=True)
    score = models.DecimalField(max_digits=10, decimal_places=6, blank=True, null=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True)
    bbox = ArrayField(base_field=models.DecimalField(max_digits=12, decimal_places=4), size=4, blank=True, null=True)
    mask_rle = models.TextField(blank=True, null=True)
    geom = models.GeometryField(srid=0, blank=True, null=True)
    linked_table = models.TextField(blank=True, null=True)
    linked_id = models.UUIDField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "detections"


class Prompt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="prompts")
    text = models.TextField()
    params = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "prompts"


class Generation(models.Model):
    STATUS_CHOICES = (("queued", "queued"), ("running", "running"), ("succeeded", "succeeded"), ("failed", "failed"))
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    prompt = models.ForeignKey(Prompt, on_delete=models.CASCADE, related_name="generations")
    model_name = models.TextField(blank=True, null=True)
    seed = models.BigIntegerField(blank=True, null=True)
    status = models.TextField(choices=STATUS_CHOICES, default="queued")
    output_asset = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True, related_name="generations_as_asset")
    output_plan = models.ForeignKey(Plan, on_delete=models.SET_NULL, null=True, blank=True, related_name="generations_as_plan")
    logs = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = "generations"


class Model3D(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="models3d")
    path = models.TextField()
    lod = models.IntegerField(default=1)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "models3d"


class SpaceMesh(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    space = models.ForeignKey(Space, on_delete=models.CASCADE)
    model3d = models.ForeignKey(Model3D, on_delete=models.CASCADE)

    class Meta:
        db_table = "space_meshes"


class WallMesh(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    wall = models.ForeignKey(Wall, on_delete=models.CASCADE)
    model3d = models.ForeignKey(Model3D, on_delete=models.CASCADE)

    class Meta:
        db_table = "wall_meshes"


class Job(models.Model):
    KIND_CHOICES = (("analyze", "analyze"), ("vectorize", "vectorize"), ("generate2d", "generate2d"), ("build3d", "build3d"))
    STATUS_CHOICES = (("queued", "queued"), ("running", "running"), ("succeeded", "succeeded"), ("failed", "failed"))

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.TextField(choices=KIND_CHOICES)
    status = models.TextField(choices=STATUS_CHOICES, default="queued")
    plan = models.ForeignKey(Plan, on_delete=models.SET_NULL, null=True, blank=True)
    asset = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(blank=True, null=True)
    finished_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = "jobs"
