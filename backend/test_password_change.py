import os
import django
from django.test import Client
from django.contrib.auth.models import User

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'app.settings')
django.setup()

from django.conf import settings
if 'testserver' not in settings.ALLOWED_HOSTS:
    settings.ALLOWED_HOSTS.append('testserver')

def test_password_change():
    client = Client()
    
    # Create a user
    username = 'pwd_test_user'
    old_password = 'old_password123'
    new_password = 'new_password456'
    
    if not User.objects.filter(username=username).exists():
        User.objects.create_user(username=username, password=old_password)
    
    # Login
    print("Logging in...")
    login_resp = client.post('/api/login/', {
        'username': username, 
        'password': old_password
    }, content_type='application/json')
    
    if login_resp.status_code != 200:
        print(f"❌ Login failed: {login_resp.status_code}")
        return

    print("✅ Login successful")
    
    # Change Password
    print("Changing password...")
    change_resp = client.post('/api/change-password/', {
        'old_password': old_password,
        'new_password': new_password
    }, content_type='application/json')
    
    if change_resp.status_code == 200:
        print("✅ Password change successful")
    else:
        print(f"❌ Password change failed: {change_resp.status_code} - {change_resp.content}")
        return

    # Verify new password works
    print("Verifying new password...")
    client.logout()
    login_resp_new = client.post('/api/login/', {
        'username': username, 
        'password': new_password
    }, content_type='application/json')
    
    if login_resp_new.status_code == 200:
        print("✅ Login with new password successful")
    else:
        print(f"❌ Login with new password failed: {login_resp_new.status_code}")

    # Verify old password fails
    print("Verifying old password fails...")
    client.logout()
    login_resp_old = client.post('/api/login/', {
        'username': username, 
        'password': old_password
    }, content_type='application/json')
    
    if login_resp_old.status_code == 401:
        print("✅ Login with old password rejected correctly")
    else:
        print(f"❌ Old password still works or other error: {login_resp_old.status_code}")

    # Cleanup
    try:
        User.objects.get(username=username).delete()
    except:
        pass

if __name__ == "__main__":
    test_password_change()
