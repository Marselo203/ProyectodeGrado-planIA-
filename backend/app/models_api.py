# backend/app/models_api.py
import uuid
from django.db import models

class Projects(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.TextField()
    client = models.TextField(null=True, blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    floors = models.IntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "projects"

class Assets(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Projects, on_delete=models.CASCADE, db_column="project_id")
    kind = models.TextField()  # 'image'|'svg'|'dxf'|'json'
    path = models.TextField()
    width_px = models.IntegerField(null=True, blank=True)
    height_px = models.IntegerField(null=True, blank=True)
    dpi = models.IntegerField(null=True, blank=True)
    checksum = models.TextField(null=True, blank=True)
    metadata = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "assets"

class Plans(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        managed = False
        db_table = "plans"

class Prompts(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Projects, on_delete=models.CASCADE, db_column="project_id")
    text = models.TextField()
    params = models.JSONField(default=dict)

    class Meta:
        managed = False
        db_table = "prompts"

class Generations(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    prompt = models.ForeignKey(Prompts, on_delete=models.CASCADE, db_column="prompt_id")
    model_name = models.TextField(null=True, blank=True)
    seed = models.BigIntegerField(null=True, blank=True)
    status = models.TextField(default="queued")
    output_asset = models.ForeignKey(Assets, null=True, blank=True, on_delete=models.SET_NULL, db_column="output_asset")
    output_plan = models.ForeignKey(Plans, null=True, blank=True, on_delete=models.SET_NULL, db_column="output_plan")
    logs = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "generations"
