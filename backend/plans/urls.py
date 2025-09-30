# plans/urls.py
from django.urls import path
from .views_analysis import analyze_plan
from django.contrib import admin
from django.urls import path, include
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)
from .views import UserDetailView

urlpatterns = [
    path("api/plans/analyze/", analyze_plan, name="analyze_plan"),
    path('me/', UserDetailView.as_view(), name='user_detail'),

    
]

