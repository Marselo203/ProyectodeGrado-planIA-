from django.contrib import admin
from rest_framework.routers import DefaultRouter
from django.urls import path, include
from plans.viewsets import SpaceViewSet
from plans.views import health
from core.views import ping
router = DefaultRouter()
router.register(r"spaces", SpaceViewSet, basename="space")
urlpatterns = [
    path('admin/', admin.site.urls),
    path("health/", health),
    path("api/ping/", ping),
    path("", include(router.urls)),

]
