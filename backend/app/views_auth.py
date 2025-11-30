# backend/app/views_auth.py
import json
from urllib.parse import parse_qs
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from rest_framework.parsers import JSONParser, FormParser, MultiPartParser

class CsrfTokenView(APIView):
    permission_classes = [permissions.AllowAny]
    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"detail": "CSRF cookie set"})

csrf_token_view = CsrfTokenView.as_view()

class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def post(self, request):
        data = request.data or {}
        if not data:
            content_type = (request.META.get("CONTENT_TYPE") or "").lower()
            raw = (request.body or b"").decode("utf-8", errors="ignore")
            if "application/json" in content_type or raw.strip().startswith(("{", "[")):
                try: data = json.loads(raw)
                except: data = {}
            elif "application/x-www-form-urlencoded" in content_type or "text/plain" in content_type:
                data = {k:v[0] for k,v in parse_qs(raw).items()}

        username = (data.get("username") or "").strip()
        password = data.get("password") or ""
        if not username or not password:
            return Response({"detail": "username y password requeridos"}, status=400)

        user = authenticate(request, username=username, password=password)
        if user is None:
            return Response({"detail": "Credenciales inválidas"}, status=401)

        login(request, user)
        return Response({
            "id": user.id, "username": user.username, "email": user.email,
            "first_name": user.first_name, "last_name": user.last_name,
        })

login_view = LoginView.as_view()

class CurrentUserView(APIView):
    def get(self, request):
        u = request.user
        return Response({
            "id": u.id, "username": u.username, "email": u.email,
            "first_name": u.first_name, "last_name": u.last_name,
            "is_superuser": u.is_superuser, "is_staff": u.is_staff,
        })

current_user_view = CurrentUserView.as_view()

class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response({"detail": "OK"})

logout_view = LogoutView.as_view()
