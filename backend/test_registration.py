import os
import django

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'app.settings')
django.setup()

from django.conf import settings
settings.ALLOWED_HOSTS.append('testserver')

from django.test import Client
from django.contrib.auth.models import User

def test_registration():
    client = Client()
    
    # Test case 0: Weak password rejected
    print("Testing weak password rejection...")
    response = client.post('/api/register/', {
        'username': 'weakuser',
        'password': 'password123',
        'email': 'weakuser@example.com',
        'first_name': 'Weak',
        'last_name': 'User'
    }, content_type='application/json')
    if response.status_code == 400:
        print("✅ Weak password rejected correctly")
    else:
        print(f"❌ Weak password test failed: {response.status_code} - {response.content}")

    # Test case 1: Successful registration
    print("\nTesting successful registration...")
    response = client.post('/api/register/', {
        'username': 'newuser',
        'password': 'StrongPassword123!',
        'email': 'newuser@example.com',
        'first_name': 'New',
        'last_name': 'User'
    }, content_type='application/json')
    
    if response.status_code == 201:
        print("✅ Registration successful")
        user = User.objects.get(username='newuser')
        print(f"   User created: {user.username}, {user.email}")
    else:
        print(f"❌ Registration failed: {response.status_code} - {response.content}")

    # Test case 2: Duplicate username
    print("\nTesting duplicate username...")
    response = client.post('/api/register/', {
        'username': 'newuser',
        'password': 'StrongPassword123!',
        'email': 'dupuser@example.com',
    }, content_type='application/json')

    if response.status_code == 400:
        print("✅ Duplicate username rejected correctly")
    else:
        print(f"❌ Duplicate username test failed: {response.status_code} - {response.content}")

    # Test case 3: Missing fields
    print("\nTesting missing fields...")
    response = client.post('/api/register/', {
        'username': 'incompleteuser',
    }, content_type='application/json')
    
    if response.status_code == 400:
        print("✅ Missing fields rejected correctly")
    else:
        print(f"❌ Missing fields test failed: {response.status_code} - {response.content}")

    # Cleanup
    try:
        User.objects.get(username='newuser').delete()
        print("\nCleanup successful")
    except:
        pass

if __name__ == "__main__":
    test_registration()
