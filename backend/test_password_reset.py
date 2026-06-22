import os
import django
import json
from django.core import mail

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'app.settings')
django.setup()

from django.conf import settings
from django.test import Client
from django.contrib.auth.models import User

def test_password_reset():
    client = Client()
    
    # Create test user
    User.objects.filter(username='resetuser').delete()
    user = User.objects.create_user(
        username='resetuser',
        email='resetuser@example.com',
        password='OldPassword123!'
    )
    print(f"Test user created: {user.username}")

    # Test case 1: Request password reset
    print("\nTesting password reset request...")
    response = client.post('/api/password-reset/', {
        'email': 'resetuser@example.com'
    }, content_type='application/json')
    
    if response.status_code == 200:
        print("✅ Password reset request successful")
    else:
        print(f"❌ Password reset request failed: {response.status_code} - {response.content}")

    # Test case 2: Check standard mail outbox length (if using locoal memory backend for tests, but we are using console)
    # Actually, we can just test if the endpoint returns 200. The token has to be generated.
    # To test the confirm endpoint, we need a valid token.
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.http import urlsafe_base64_encode
    from django.utils.encoding import force_bytes
    
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)

    print("\nTesting password reset confirm with strong password...")
    response = client.post('/api/password-reset/confirm/', {
        'uid': uid,
        'token': token,
        'new_password': 'NewStrongPassword123!'
    }, content_type='application/json')

    if response.status_code == 200:
        print("✅ Password reset confirm successful")
    else:
        print(f"❌ Password reset confirm failed: {response.status_code} - {response.content}")

    # Test case 3: Login with new password
    print("\nTesting login with new password...")
    response = client.post('/api/login/', {
        'username': 'resetuser',
        'password': 'NewStrongPassword123!'
    }, content_type='application/json')
    
    if response.status_code == 200:
        print("✅ Login with new password successful")
    else:
        print(f"❌ Login with new password failed: {response.status_code} - {response.content}")

    # Cleanup
    User.objects.filter(username='resetuser').delete()
    print("\nCleanup successful")

if __name__ == "__main__":
    test_password_reset()
