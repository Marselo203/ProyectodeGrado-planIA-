# backend/app/urls.py
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from .views_auth import (
    csrf_token_view, login_view, logout_view, current_user_view, 
    register_view, change_password_view, password_reset_request_view, 
    password_reset_confirm_view
)
from .views_api import (
    ProjectListCreateView,
    AssetUploadView,
    SvgSaveView,
    PromptCreateView,
    GenerationCreateView,
    AssetListView,
    DXFExportView,   # ⬅️ NUEVO
)

urlpatterns = [
    path("admin/", admin.site.urls),

    # Auth
    path("api/csrf-token/", csrf_token_view),
    path("api/login/", login_view),
    path("api/logout/", logout_view),
    path("api/current_user/", current_user_view),
    path("api/register/", register_view),
    path("api/change-password/", change_password_view),
    path("api/password-reset/", password_reset_request_view),
    path("api/password-reset/confirm/", password_reset_confirm_view),

    # Proyectos / assets / generación
    path("api/projects/", ProjectListCreateView.as_view()),
    path("api/assets/svg/", SvgSaveView.as_view()),
    path("api/assets/", AssetUploadView.as_view()),
    path("api/prompts/", PromptCreateView.as_view()),
    path("api/generations/", GenerationCreateView.as_view()),

    # Planes (app 'plans')
    path("api/", include("plans.urls")),

    # Listar assets
    path("api/assets/list/", AssetListView.as_view()),
    path("api/projects/<uuid:project_id>/assets/", AssetListView.as_view()),

    # ⬇️ Exportar SVG → DXF
    path("api/dxf/export/", DXFExportView.as_view()),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
