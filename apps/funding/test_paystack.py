import hashlib
import hmac
import json
from datetime import timedelta
from io import StringIO
from unittest import mock

import requests
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.common.testing import client_for, make_user
from apps.funding.gateways.base import GatewayError
from apps.funding.gateways.paystack import PaystackGateway, from_paystack, to_paystack
from apps.funding.models import FundingRequest

SECRET = "sk_test_unit"
SETTINGS = {
    "PAYMENT_WEBHOOK_SECRET": "test-webhook-secret",
    "PAYMENT_GATEWAY": "apps.funding.gateways.paystack.PaystackGateway",
    "PAYSTACK_SECRET_KEY": SECRET,
    "FRONTEND_URL": "https://app.example.com",
}


def reply(status_code=200, body=None):
    response = mock.Mock()
    response.status_code = status_code
    response.ok = status_code < 400
    response.json.return_value = body if body is not None else {}
    return response


def signed(payload):
    body = json.dumps(payload).encode()
    return body, hmac.new(SECRET.encode(), body, hashlib.sha512).hexdigest()


def charge(funding, amount=None, event="charge.success", status="success", currency="NGN"):
    return {
        "event": event,
        "data": {
            "id": 991,
            "reference": to_paystack(funding.id),
            "status": status,
            "amount": funding.amount if amount is None else amount,
            "currency": currency,
        },
    }


def balance(user):
    user.wallet.refresh_from_db()
    return user.wallet.balance


@override_settings(**SETTINGS)
class PaystackReferenceTests(TestCase):
    def test_reference_round_trip(self):
        funding_id = "fnd_Ab-c_D9"
        reference = to_paystack(funding_id)
        self.assertNotIn("_", reference)
        self.assertEqual(from_paystack(reference), funding_id)


@override_settings(**SETTINGS)
class PaystackCheckoutTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client = client_for(self.user)

    def initiate(self):
        return self.client.post("/api/v1/funding/initiate/", {"amount": 50_000}, format="json")

    @mock.patch("apps.funding.gateways.paystack.requests.post")
    def test_initiate_returns_paystack_checkout(self, post):
        post.return_value = reply(
            body={"status": True, "data": {"authorization_url": "https://checkout.paystack.com/abc"}}
        )
        res = self.initiate()

        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()["checkout_url"], "https://checkout.paystack.com/abc")
        sent = post.call_args.kwargs
        self.assertEqual(sent["headers"]["Authorization"], f"Bearer {SECRET}")
        self.assertEqual(sent["json"]["amount"], 50_000)
        self.assertEqual(sent["json"]["email"], self.user.email)
        funding = FundingRequest.objects.get()
        self.assertEqual(sent["json"]["reference"], to_paystack(funding.id))
        self.assertEqual(
            sent["json"]["callback_url"], f"https://app.example.com/add-money/{funding.id}"
        )

    @mock.patch("apps.funding.gateways.paystack.requests.post")
    def test_paystack_refusal_fails_the_request(self, post):
        post.return_value = reply(400, {"status": False, "message": "Invalid key"})
        res = self.initiate()

        self.assertEqual(res.status_code, 502)
        funding = FundingRequest.objects.get()
        self.assertEqual(funding.status, FundingRequest.Status.FAILED)
        self.assertEqual(funding.status_message, "Invalid key")

    @mock.patch("apps.funding.gateways.paystack.requests.post")
    def test_network_error_fails_the_request(self, post):
        post.side_effect = requests.ConnectionError("down")
        res = self.initiate()

        self.assertEqual(res.status_code, 502)
        self.assertEqual(FundingRequest.objects.get().status, FundingRequest.Status.FAILED)

    @mock.patch("apps.funding.gateways.paystack.requests.post")
    def test_non_json_reply_raises_gateway_error(self, post):
        response = reply(502)
        response.json.side_effect = ValueError("not json")
        post.return_value = response
        funding = FundingRequest(user=self.user, wallet=self.user.wallet, amount=50_000)
        funding.id = "fnd_x"

        with self.assertRaises(GatewayError):
            PaystackGateway().create_checkout(funding)


@override_settings(**SETTINGS)
class PaystackWebhookTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.funding = FundingRequest.objects.create(
            user=self.user, wallet=self.user.wallet, amount=50_000, provider="paystack"
        )

    def post(self, payload, signature=None):
        body, good = signed(payload)
        return APIClient().post(
            "/api/v1/funding/webhook/",
            data=body,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE=good if signature is None else signature,
        )

    def test_successful_charge_credits_wallet(self):
        res = self.post(charge(self.funding))

        self.assertEqual(res.status_code, 200)
        self.funding.refresh_from_db()
        self.assertEqual(self.funding.status, FundingRequest.Status.SUCCESS)
        self.assertEqual(self.funding.provider_reference, "991")
        self.assertEqual(balance(self.user), 50_000)

    def test_repeated_webhook_credits_once(self):
        self.post(charge(self.funding))
        self.post(charge(self.funding))
        self.assertEqual(balance(self.user), 50_000)

    def test_bad_signature_is_rejected(self):
        res = self.post(charge(self.funding), signature="nope")

        self.assertEqual(res.status_code, 401)
        self.assertEqual(balance(self.user), 0)

    def test_signature_from_mock_secret_is_rejected(self):
        body = json.dumps(charge(self.funding)).encode()
        wrong = hmac.new(b"test-webhook-secret", body, hashlib.sha512).hexdigest()
        res = APIClient().post(
            "/api/v1/funding/webhook/",
            data=body,
            content_type="application/json",
            HTTP_X_PAYSTACK_SIGNATURE=wrong,
        )
        self.assertEqual(res.status_code, 401)

    def test_other_events_are_acknowledged_and_ignored(self):
        res = self.post(charge(self.funding, event="transfer.success"))

        self.assertEqual(res.status_code, 200)
        self.funding.refresh_from_db()
        self.assertEqual(self.funding.status, FundingRequest.Status.PENDING)
        self.assertEqual(balance(self.user), 0)

    def test_non_naira_charge_is_ignored(self):
        self.post(charge(self.funding, currency="USD"))
        self.funding.refresh_from_db()
        self.assertEqual(self.funding.status, FundingRequest.Status.PENDING)

    def test_amount_mismatch_goes_to_review(self):
        self.post(charge(self.funding, amount=10_000))

        self.funding.refresh_from_db()
        self.assertEqual(self.funding.status, FundingRequest.Status.REVIEW)
        self.assertEqual(balance(self.user), 0)

    def test_unknown_reference_is_acknowledged(self):
        payload = charge(self.funding)
        payload["data"]["reference"] = "someone.else"
        res = self.post(payload)
        self.assertEqual(res.status_code, 200)


@override_settings(**SETTINGS)
class ReconcileFundingTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def stale(self, minutes=30):
        funding = FundingRequest.objects.create(
            user=self.user, wallet=self.user.wallet, amount=50_000, provider="paystack"
        )
        FundingRequest.objects.filter(pk=funding.pk).update(
            created_at=timezone.now() - timedelta(minutes=minutes)
        )
        return funding

    def run_command(self):
        out = StringIO()
        call_command("reconcile_funding", stdout=out)
        return out.getvalue()

    @mock.patch("apps.funding.gateways.paystack.requests.get")
    def test_lost_webhook_is_recovered(self, get):
        funding = self.stale()
        get.return_value = reply(
            body={"status": True, "data": {"status": "success", "amount": 50_000, "id": 7}}
        )

        self.assertIn("Settled 1", self.run_command())
        funding.refresh_from_db()
        self.assertEqual(funding.status, FundingRequest.Status.SUCCESS)
        self.assertEqual(balance(self.user), 50_000)
        self.assertIn(to_paystack(funding.id), get.call_args.args[0])

    @mock.patch("apps.funding.gateways.paystack.requests.get")
    def test_abandoned_payment_stays_pending(self, get):
        funding = self.stale()
        get.return_value = reply(body={"status": True, "data": {"status": "abandoned"}})

        self.assertIn("Settled 0", self.run_command())
        funding.refresh_from_db()
        self.assertEqual(funding.status, FundingRequest.Status.PENDING)

    @mock.patch("apps.funding.gateways.paystack.requests.get")
    def test_fresh_requests_are_left_alone(self, get):
        self.stale(minutes=1)
        self.run_command()
        get.assert_not_called()

    @mock.patch("apps.funding.gateways.paystack.requests.get")
    def test_network_error_is_skipped(self, get):
        funding = self.stale()
        get.side_effect = requests.Timeout("slow")

        self.assertIn("Settled 0", self.run_command())
        funding.refresh_from_db()
        self.assertEqual(funding.status, FundingRequest.Status.PENDING)
