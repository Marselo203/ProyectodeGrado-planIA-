from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from nlp_module.processor import process_prompt_to_json
from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.middleware.csrf import get_token
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
@ensure_csrf_cookie
def login_view(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return JsonResponse({'success': True, 'user': {'username': user.username, 'id': user.id, 'is_superuser': user.is_superuser}})
        else:
            return JsonResponse({'success': False, 'error': 'Credenciales inválidas'}, status=400)
    return JsonResponse({'error': 'Método no permitido'}, status=405)

def logout_view(request):
    if request.method == 'POST':
        logout(request)
        return JsonResponse({'success': True})
    return JsonResponse({'error': 'Método no permitido'}, status=405)

@ensure_csrf_cookie
def get_current_user(request):
    if request.user.is_authenticated:
        user = request.user
    # Obtener los permisos del usuario (puede ser por grupo o individual)
        permissions = user.get_all_permissions()
    return JsonResponse({
        'isAuthenticated': True,
        'user': {
            'username': user.username,
            'id': user.id,
            'is_superuser': user.is_superuser,
            'permissions': list(permissions),
        }
    })
class PlanProcessorView(APIView):
    """
    API View que recibe un prompt de texto y devuelve las
    características del plano en formato JSON.
    """
    def post(self, request, *args, **kwargs):
        prompt = request.data.get('prompt')

        if not prompt:
            return Response(
                {"error": "El campo 'prompt' es requerido."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            # Llamamos a nuestro módulo de PLN
            result_json = process_prompt_to_json(prompt)
            return Response(result_json, status=status.HTTP_200_OK)
        except Exception as e:
            # Loguear el error real en un sistema de monitoreo
            print(f"Error procesando el prompt: {e}")
            return Response(
                {"error": "Ocurrió un error interno al procesar la solicitud."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )