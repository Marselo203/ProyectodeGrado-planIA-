import os
import django

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'app.settings')
django.setup()

from django.test import Client
from django.contrib.auth.models import User

from django.conf import settings
if 'testserver' not in settings.ALLOWED_HOSTS:
    settings.ALLOWED_HOSTS.append('testserver')

def test_logout():
    client = Client()
    
    # Create a user
    username = 'logout_test_user'
    password = 'password123'
    if not User.objects.filter(username=username).exists():
        User.objects.create_user(username=username, password=password)
    
    # Login
    print("Logging in...")
    login_resp = client.post('/api/login/', {
        'username': username, 
        'password': password
    }, content_type='application/json')
    
    if login_resp.status_code != 200:
        print(f"❌ Login failed: {login_resp.status_code}")
        return

    print("✅ Login successful")
    
    # Logout
    print("Logging out...")
    logout_resp = client.post('/api/logout/')
    
    if logout_resp.status_code == 200:
        print("✅ Logout successful")
    else:
        print(f"❌ Logout failed: {logout_resp.status_code} - {logout_resp.content}")

    # Test logout without login (should also be 200 now with AllowAny)
    print("Testing logout without session...")
    client.logout() # Clear client session
    logout_resp_anon = client.post('/api/logout/')
    
    if logout_resp_anon.status_code == 200:
        print("✅ Anonymous logout successful (idempotent)")
    else:
        print(f"❌ Anonymous logout failed: {logout_resp_anon.status_code} - {logout_resp_anon.content}")

    # Cleanup
    try:
        User.objects.get(username=username).delete()
    except:
        pass

if __name__ == "__main__":
    test_logout()
