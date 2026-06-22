# backend/app/views_auth.py
import json
import re
from urllib.parse import parse_qs
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.core.mail import send_mail
from django.core.validators import validate_email as dj_validate_email
from django.core.exceptions import ValidationError
from django.conf import settings
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from rest_framework.parsers import JSONParser, FormParser, MultiPartParser

# Backend de autenticación a usar al iniciar sesión manualmente (un solo backend configurado)
AUTH_BACKEND = "django.contrib.auth.backends.ModelBackend"

# Usuario: letras, números, punto, guion y guion bajo (igual que el frontend)
USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]+$")


def validate_username_value(username):
    """Devuelve un mensaje de error si el usuario no es válido, o None."""
    if not username:
        return "El nombre de usuario es requerido"
    if len(username) < 3:
        return "El nombre de usuario debe tener al menos 3 caracteres"
    if not USERNAME_RE.match(username):
        return "El usuario solo puede contener letras, números, punto, guion y guion bajo"
    return None


def validate_email_value(email):
    """Devuelve un mensaje de error si el correo no es válido, o None."""
    if not email:
        return "El correo electrónico es requerido"
    try:
        dj_validate_email(email)
    except ValidationError:
        return "El correo electrónico no es válido"
    return None


def validate_password_strength(password):
    """Política de contraseña fuerte (igual que el frontend). Devuelve error o None."""
    if not password or len(password) < 8:
        return "La contraseña debe tener al menos 8 caracteres"
    if not re.search(r"[A-Z]", password):
        return "La contraseña debe incluir al menos una letra mayúscula"
    if not re.search(r"[a-z]", password):
        return "La contraseña debe incluir al menos una letra minúscula"
    if not re.search(r"[0-9]", password):
        return "La contraseña debe incluir al menos un número"
    if not re.search(r"[^A-Za-z0-9]", password):
        return "La contraseña debe incluir al menos un carácter especial"
    return None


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
        username = (data.get("username") or "").strip()
        password = data.get("password") or ""
        email = (data.get("email") or "").strip()
        first_name = data.get("first_name", "")
        last_name = data.get("last_name", "")

        # Validaciones de formato (mismas reglas que el frontend)
        err = validate_username_value(username)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)

        err = validate_email_value(email)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)

        err = validate_password_strength(password)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)

        # Unicidad (sin distinguir mayúsculas/minúsculas)
        if User.objects.filter(username__iexact=username).exists():
            return Response(
                {"detail": "El nombre de usuario ya existe"},
                status=status.HTTP_400_BAD_REQUEST
            )

        if User.objects.filter(email__iexact=email).exists():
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
            # Inicia sesión automáticamente para que la sesión quede activa en el frontend
            login(request, user, backend=AUTH_BACKEND)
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

        # La nueva contraseña debe cumplir la política fuerte (igual que el registro)
        err = validate_password_strength(new_password)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)

        if old_password == new_password:
            return Response(
                {"detail": "La nueva contraseña debe ser diferente a la actual"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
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

class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get("email")
        if not email:
            return Response({"detail": "Se requiere el correo electrónico"}, status=status.HTTP_400_BAD_REQUEST)

        users = User.objects.filter(email=email)
        if users.exists():
            for user in users:
                uid = urlsafe_base64_encode(force_bytes(user.pk))
                token = default_token_generator.make_token(user)
                # Frontend URL para reset password
                reset_link = f"http://localhost:5173/reset-password?uid={uid}&token={token}"
                
                subject = "Recuperación de Contraseña"
                message = f"Hola {user.username},\n\nHas solicitado restablecer tu contraseña. Haz clic en el siguiente enlace para crear una nueva:\n\n{reset_link}\n\nSi no solicitaste este cambio, ignora este correo."
                
                send_mail(
                    subject,
                    message,
                    settings.DEFAULT_FROM_EMAIL,
                    [user.email],
                    fail_silently=False,
                )
        
        # Siempre respondemos algo genérico para evitar enumeración de correos
        return Response({"detail": "Si el correo está registrado, se ha enviado un enlace de recuperación."})

password_reset_request_view = PasswordResetRequestView.as_view()

class PasswordResetConfirmView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        uidb64 = request.data.get("uid")
        token = request.data.get("token")
        new_password = request.data.get("new_password")

        if not uidb64 or not token or not new_password:
            return Response({"detail": "Faltan parámetros requeridos"}, status=status.HTTP_400_BAD_REQUEST)

        # Validación de contraseña fuerte
        err = validate_password_strength(new_password)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)

        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            user = None

        if user is not None and default_token_generator.check_token(user, token):
            user.set_password(new_password)
            user.save()
            return Response({"detail": "Contraseña restablecida exitosamente"})
        else:
            return Response({"detail": "El enlace de recuperación es inválido o ha expirado"}, status=status.HTTP_400_BAD_REQUEST)

password_reset_confirm_view = PasswordResetConfirmView.as_view()
