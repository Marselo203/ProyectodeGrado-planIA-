from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.db import connection

@api_view(["GET"])
def health(request):
    with connection.cursor() as cur:
        cur.execute("SELECT PostGIS_Full_Version();")
        postgis_ver = cur.fetchone()[0]
    return Response({"status": "ok", "postgis": postgis_ver})
