#backend/app/serializers_api.py
from rest_framework import serializers
from .models_api import Projects, Assets, Prompts, Generations

class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Projects
        fields = ["id", "name", "client", "created_by", "created_at"]
        read_only_fields = ["id", "created_by", "created_at"]

class AssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = Assets
        fields = ["id","project","kind","path","width_px","height_px","dpi","checksum","metadata","created_at"]
        read_only_fields = ["id","width_px","height_px","dpi","checksum","created_at","path","kind"]

class PromptSerializer(serializers.ModelSerializer):
    class Meta:
        model = Prompts
        fields = ["id","project","text","params"]

class GenerationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Generations
        fields = ["id","prompt","model_name","seed","status","output_asset","output_plan","logs","created_at","finished_at"]
        read_only_fields = ["id","status","output_asset","output_plan","logs","created_at","finished_at"]
