#backend/app/settings.py
import os
from pathlib import Path
import environ

BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env(
    DEBUG=(bool, False),
)
# Carga variables desde backend/.env si existe (además de env_file de docker-compose)
environ.Env.read_env(BASE_DIR / '.env')

DEBUG = env.bool('DEBUG', default=False)
SECRET_KEY = env('SECRET_KEY', default='inseguro-dev')
ALLOWED_HOSTS = ['*']
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL  = "/media/"

# Envia correos a la consola (útil para recuperar contraseña en dev sin SMTP)
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
DEFAULT_FROM_EMAIL = 'no-reply@plania-app.com'

INSTALLED_APPS = [
    # Django
    "app.apps.AppConfig",   # ⬅️ IMPORTANTE

    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Terceros
    "rest_framework",
    "plans",
    "corsheaders",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",      # <-- debe ir muy arriba
    "django.middleware.security.SecurityMiddleware",
    

    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}
from datetime import timedelta

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60), # Tiempo de vida del token de acceso
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),   # Tiempo de vida del token de refresco
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,

    'ALGORITHM': 'HS256',
    'SIGNING_KEY': 'your-secret-key', # ¡Cámbialo por una clave secreta segura!
    'VERIFYING_KEY': None,
    'AUDIENCE': None,
    'ISSUER': None,
    'JWK_URL': None,
    'LEEWAY': 0,

    'AUTH_HEADER_TYPES': ('Bearer',),
    'AUTH_HEADER_NAME': 'HTTP_AUTHORIZATION',
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
    'USER_AUTHENTICATION_RULE': 'rest_framework_simplejwt.authentication.default_user_authentication_rule',

    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
    'TOKEN_TYPE_CLAIM': 'token_type',
    'TOKEN_USER_CLASS': 'rest_framework_simplejwt.models.TokenUser',

    'JTI_CLAIM': 'jti',

    'SLIDING_TOKEN_LIFETIME': timedelta(minutes=5),
    'SLIDING_TOKEN_REFRESH_LIFETIME': timedelta(days=1),
}
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Si luego quieres templates propios, crea backend/templates y se detectará aquí:
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

ROOT_URLCONF = 'app.urls'
WSGI_APPLICATION = 'app.wsgi.application'

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",  # <-- obligatorio
        "NAME": env("POSTGRES_DB", default="app_db"),
        "USER": env("POSTGRES_USER", default="marselo"),
        "PASSWORD": env("POSTGRES_PASSWORD", default="marselo123"),
        "HOST": env("POSTGRES_HOST", default="db"),
        "PORT": env("POSTGRES_PORT", default="5432"),
    }
}

# Archivos estáticos (útil para prod)
STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Idioma/Hora
LANGUAGE_CODE = env('LANGUAGE_CODE', default='es')
TIME_ZONE = env('TIME_ZONE', default='America/La_Paz')
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# CORS para el front
CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",          # Vite
    "http://127.0.0.1:5173",
    "https://ira-kitcheny-barbra.ngrok-free.dev",  # si sirves front desde aquí
]
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://frontend:5173",
        "https://ira-kitcheny-barbra.ngrok-free.dev",  ]
AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
]
SITE_ID = 1
# Cookies (si tu front corre en otro dominio/origen)
SESSION_COOKIE_SAMESITE = "Lax"   # usar "None" si hay *cross-site* real; entonces también SECURE=True
CSRF_COOKIE_SAMESITE = "Lax"      # idem comentario de arriba
SESSION_COOKIE_SECURE = False      # True en prod/HTTPS
CSRF_COOKIE_SECURE = False         # True en prod/HTTPS

# URLs de redirección después del login
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/'
