# plans/urls.py
from django.urls import path
from .views_analysis import analyze_plan

urlpatterns = [
    path("api/plans/analyze/", analyze_plan, name="analyze_plan"),
]
