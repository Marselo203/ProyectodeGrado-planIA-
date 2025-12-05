# backend/app/views_auth.py
import json
from urllib.parse import parse_qs
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.models import User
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
    permission_classes = [permissions.AllowAny]
    def post(self, request):
        logout(request)
        return Response({"detail": "OK"})

logout_view = LogoutView.as_view()

class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def post(self, request):
        data = request.data
        username = data.get("username")
        password = data.get("password")
        email = data.get("email")
        first_name = data.get("first_name", "")
        last_name = data.get("last_name", "")

        if not username or not password:
            return Response(
                {"detail": "Username y password son requeridos"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        if User.objects.filter(username=username).exists():
            return Response(
                {"detail": "El nombre de usuario ya existe"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        if email and User.objects.filter(email=email).exists():
            return Response(
                {"detail": "El correo electrónico ya está registrado"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            user = User.objects.create_user(
                username=username,
                password=password,
                email=email,
                first_name=first_name,
                last_name=last_name
            )
            return Response({
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name
            }, status=status.HTTP_201_CREATED)
        except Exception as e:
            return Response(
                {"detail": str(e)}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

register_view = RegisterView.as_view()

class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        data = request.data
        old_password = data.get("old_password")
        new_password = data.get("new_password")

        if not old_password or not new_password:
            return Response(
                {"detail": "Se requiere contraseña actual y nueva"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        if not user.check_password(old_password):
            return Response(
                {"detail": "La contraseña actual es incorrecta"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Validaciones extra podrían ir aquí (largo, complejidad, etc)
            if len(new_password) < 6:
                 return Response(
                    {"detail": "La nueva contraseña debe tener al menos 6 caracteres"}, 
                    status=status.HTTP_400_BAD_REQUEST
                )

            user.set_password(new_password)
            user.save()
            # Mantiene la sesión activa después del cambio de contraseña
            update_session_auth_hash(request, user)
            
            return Response({"detail": "Contraseña actualizada correctamente"})
        except Exception as e:
            return Response(
                {"detail": str(e)}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

change_password_view = ChangePasswordView.as_view()
