import hashlib
import hmac
import json

from django.conf import settings

from .base import BaseGateway, WebhookEvent


class MockGateway(BaseGateway):
    name = "mock"

    def create_checkout(self, funding):
        return f"http://localhost:3000/mock-checkout/{funding.id}"

    def is_valid_webhook(self, headers, body):
        expected = hmac.new(
            settings.PAYMENT_WEBHOOK_SECRET.encode(), body, hashlib.sha512
        ).hexdigest()
        received = headers.get("X-Gateway-Signature", "")
        return hmac.compare_digest(expected, received)

    def parse_webhook(self, body):
        data = json.loads(body)
        return WebhookEvent(
            reference=data["reference"],
            status=data["status"],
            amount=int(data["amount"]),
            provider_reference=data.get("provider_reference", ""),
        )