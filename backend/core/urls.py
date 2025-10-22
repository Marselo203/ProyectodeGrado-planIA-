from django.urls import path, include
from . import views

urlpatterns = [
    path('api/csrf-token/', views.get_csrf_token, name='csrf_token'),
    path('api/login/', views.login_view, name='login'),
    path('api/logout/', views.logout_view, name='logout'),
    path('api/profile/', views.user_profile, name='user_profile'),
    path('api/check-auth/', views.check_auth, name='check_auth'),
    path('admin/', include('admin.site.urls')),
]