import hashlib
import hmac
import json

import requests
from django.conf import settings

from .base import BaseGateway, GatewayError, WebhookEvent

API = "https://api.paystack.co"
TIMEOUT = (5, 30)


def to_paystack(funding_id):
    return funding_id.replace("_", ".")


def from_paystack(reference):
    return reference.replace(".", "_")


class PaystackGateway(BaseGateway):
    name = "paystack"

    def _headers(self):
        return {"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"}

    def create_checkout(self, funding):
        try:
            response = requests.post(
                f"{API}/transaction/initialize",
                headers=self._headers(),
                json={
                    "email": funding.user.email,
                    "amount": funding.amount,
                    "currency": "NGN",
                    "reference": to_paystack(funding.id),
                    "callback_url": f"{settings.FRONTEND_URL}/add-money/{funding.id}",
                },
                timeout=TIMEOUT,
            )
            data = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise GatewayError("Could not reach Paystack.") from exc

        if not response.ok or not data.get("status"):
            raise GatewayError(data.get("message", "Paystack refused the request."))
        return data["data"]["authorization_url"]

    def is_valid_webhook(self, headers, body):
        expected = hmac.new(
            settings.PAYSTACK_SECRET_KEY.encode(), body, hashlib.sha512
        ).hexdigest()
        received = headers.get("X-Paystack-Signature", "")
        return hmac.compare_digest(expected, received)

    def parse_webhook(self, body):
        data = json.loads(body)
        payload = data["data"]
        paid = (
            data.get("event") == "charge.success"
            and payload.get("status") == "success"
            and payload.get("currency") == "NGN"
        )
        return WebhookEvent(
            reference=from_paystack(str(payload.get("reference", ""))),
            status="success" if paid else "ignored",
            amount=int(payload.get("amount", 0)),
            provider_reference=str(payload.get("id", "")),
        )

    def verify(self, funding):
        try:
            response = requests.get(
                f"{API}/transaction/verify/{to_paystack(funding.id)}",
                headers=self._headers(),
                timeout=TIMEOUT,
            )
            data = response.json()
        except (requests.RequestException, ValueError):
            return None

        if not data.get("status"):
            return None
        payload = data["data"]
        status = payload.get("status")
        if status not in ("success", "failed"):
            return None
        return WebhookEvent(
            reference=funding.id,
            status=status,
            amount=int(payload.get("amount", 0)),
            provider_reference=str(payload.get("id", "")),
        )
