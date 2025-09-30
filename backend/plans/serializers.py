# plans/serializers.py
from rest_framework_gis.serializers import GeoModelSerializer
from .models import Space
from rest_framework import serializers
from django.contrib.auth import get_user_model

User = get_user_model()
class SpaceSerializer(GeoModelSerializer):
    class Meta:
        model = Space
        fields = ("id", "plan", "name", "level", "height_m", "geom", "area_m2")
# plans/serializers.py (o users/serializers.py)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'first_name', 'last_name') # Campos que quieras exponer