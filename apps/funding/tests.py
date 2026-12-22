import hashlib
import hmac
import threading

from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from apps.common.testing import client_for, make_user, sign_webhook
from apps.funding.models import FundingRequest
from apps.ledger.models import LedgerEntry
from apps.transactions.models import Transaction

SETTINGS = {
    "PAYMENT_WEBHOOK_SECRET": "test-webhook-secret",
    "PAYMENT_GATEWAY": "apps.funding.gateways.mock.MockGateway",
}


def balance(user):
    user.wallet.refresh_from_db()
    return user.wallet.balance


def post_webhook(payload, signature=None, body=None):
    signed_body, good_signature = sign_webhook(payload)
    return APIClient().post(
        "/api/v1/funding/webhook/",
        data=body if body is not None else signed_body,
        content_type="application/json",
        HTTP_X_GATEWAY_SIGNATURE=signature if signature is not None else good_signature,
    )


@override_settings(**SETTINGS)
class FundingTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client = client_for(self.user)

    def initiate(self, amount=50_000):
        return self.client.post("/api/v1/funding/initiate/", {"amount": amount}, format="json")

    def payload(self, funding_id, status="success", amount=50_000):
        return {
            "reference": funding_id,
            "status": status,
            "amount": amount,
            "provider_reference": "gw-1",
        }

    def test_initiate_creates_pending_request(self):
        res = self.initiate()
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual(body["status"], "pending")
        self.assertIn(body["id"], body["checkout_url"])
        self.assertEqual(balance(self.user), 0)

    def test_initiate_amount_limits(self):
        self.assertEqual(self.initiate(9_999).status_code, 400)
        self.assertEqual(self.initiate(50_000_001).status_code, 400)
        self.assertFalse(FundingRequest.objects.exists())

    def test_valid_webhook_credits_once(self):
        funding_id = self.initiate().json()["id"]
        first = post_webhook(self.payload(funding_id))
        second = post_webhook(self.payload(funding_id))

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(balance(self.user), 50_000)
        self.assertEqual(LedgerEntry.objects.filter(wallet=self.user.wallet).count(), 1)
        self.assertEqual(FundingRequest.objects.get().status, FundingRequest.Status.SUCCESS)
        txn = Transaction.objects.get()
        self.assertEqual(txn.type, Transaction.Type.FUNDING)
        self.assertEqual(txn.amount, 50_000)

    def test_bad_signature_rejected(self):
        funding_id = self.initiate().json()["id"]
        res = post_webhook(self.payload(funding_id), signature="0" * 128)
        self.assertEqual(res.status_code, 401)
        self.assertEqual(balance(self.user), 0)

    def test_missing_signature_rejected(self):
        funding_id = self.initiate().json()["id"]
        res = post_webhook(self.payload(funding_id), signature="")
        self.assertEqual(res.status_code, 401)
        self.assertEqual(balance(self.user), 0)

    def test_tampered_body_rejected(self):
        funding_id = self.initiate().json()["id"]
        _, signature = sign_webhook(self.payload(funding_id))
        tampered, _ = sign_webhook(self.payload(funding_id, amount=5_000_000))
        res = post_webhook(self.payload(funding_id), signature=signature, body=tampered)
        self.assertEqual(res.status_code, 401)
        self.assertEqual(balance(self.user), 0)

    def test_amount_mismatch_goes_to_review(self):
        funding_id = self.initiate().json()["id"]
        post_webhook(self.payload(funding_id, amount=100))
        funding = FundingRequest.objects.get()
        self.assertEqual(funding.status, FundingRequest.Status.REVIEW)
        self.assertEqual(balance(self.user), 0)

        post_webhook(self.payload(funding_id))
        self.assertEqual(balance(self.user), 0)

    def test_failed_payment_does_not_credit(self):
        funding_id = self.initiate().json()["id"]
        post_webhook(self.payload(funding_id, status="failed"))
        post_webhook(self.payload(funding_id))
        self.assertEqual(FundingRequest.objects.get().status, FundingRequest.Status.FAILED)
        self.assertEqual(balance(self.user), 0)

    def test_unknown_status_is_ignored(self):
        funding_id = self.initiate().json()["id"]
        post_webhook(self.payload(funding_id, status="pending"))
        self.assertEqual(FundingRequest.objects.get().status, FundingRequest.Status.PENDING)
        self.assertEqual(balance(self.user), 0)

    def test_unknown_reference_is_ignored(self):
        res = post_webhook(self.payload("fnd_does_not_exist"))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "ignored")

    def test_malformed_payload(self):
        body = b"not json"
        signature = hmac.new(b"test-webhook-secret", body, hashlib.sha512).hexdigest()
        res = post_webhook({}, signature=signature, body=body)
        self.assertEqual(res.status_code, 400)

    def test_users_only_see_their_own_funding(self):
        funding_id = self.initiate().json()["id"]
        other = client_for(make_user())
        self.assertEqual(other.get(f"/api/v1/funding/{funding_id}/").status_code, 404)
        self.assertEqual(other.get("/api/v1/funding/").json()["count"], 0)


@override_settings(**SETTINGS)
class FundingConcurrencyTests(TransactionTestCase):
    def test_parallel_webhooks_credit_once(self):
        user = make_user()
        funding_id = client_for(user).post(
            "/api/v1/funding/initiate/", {"amount": 50_000}, format="json"
        ).json()["id"]
        payload = {"reference": funding_id, "status": "success", "amount": 50_000}
        barrier = threading.Barrier(8)
        codes = []

        def worker():
            try:
                barrier.wait()
                codes.append(post_webhook(payload).status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(codes, [200] * 8)
        self.assertEqual(balance(user), 50_000)
        self.assertEqual(LedgerEntry.objects.filter(wallet=user.wallet).count(), 1)
