# backend/plans/urls.py
from django.urls import path
from . import views_generation

urlpatterns = [
    path("plans/generations/start/", views_generation.start_generation, name="start_generation"),
    path("generation/import/", views_generation.import_and_vectorize_plan, name="import_plan"),

]
