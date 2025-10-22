from django.urls import path, include
from django.contrib import admin
from django.urls import path, include
from .views import PlanProcessorView
from . import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path('', include('mainapp.urls')),
   
]
