import hashlib
import hmac
import json
import secrets

from django.conf import settings
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.pin import set_pin
from apps.wallets.services import credit_wallet

TEST_PIN = "4826"


def make_user(email=None, balance=0):
    email = email or f"user_{secrets.token_hex(4)}@example.com"
    user = User.objects.create_user(
        email=email, password="Sturdy-Pass-123", first_name="Test", last_name="User"
    )
    set_pin(user, TEST_PIN)
    if balance:
        credit_wallet(user.wallet.id, balance, f"seed_{secrets.token_hex(6)}", "Seed")
        user.wallet.refresh_from_db()
    return user


def client_for(user):
    cache.clear()
    client = APIClient()
    client.force_authenticate(user)
    return client


def sign_webhook(payload):
    body = json.dumps(payload).encode()
    signature = hmac.new(
        settings.PAYMENT_WEBHOOK_SECRET.encode(), body, hashlib.sha512
    ).hexdigest()
    return body, signature
