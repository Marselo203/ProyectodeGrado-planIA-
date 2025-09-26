from django.http import JsonResponse

def ping(request):
    return JsonResponse({'status': 'ok', 'service': 'django', 'message': 'pong'})
