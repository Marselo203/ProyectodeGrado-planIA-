# plans/serializers.py
from rest_framework_gis.serializers import GeoModelSerializer
from .models import Space

class SpaceSerializer(GeoModelSerializer):
    class Meta:
        model = Space
        fields = ("id", "plan", "name", "level", "height_m", "geom", "area_m2")
