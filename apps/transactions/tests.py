import threading
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.airtime.services import buy_airtime
from apps.common.testing import TEST_PIN, client_for, make_user
from apps.data.models import DataPlan
from apps.ledger.models import LedgerEntry
from apps.transactions.models import Transaction
from apps.transactions.services import (
    OK,
    REJECTED,
    ProviderResult,
    expire_pending,
    process_purchase,
    settle,
)

GOOD = "08031234567"
REJECT = "08031230000"
LATE_OK = "08031239999"
LATE_FAIL = "08031238888"


def balance(user):
    user.wallet.refresh_from_db()
    return user.wallet.balance


def ledger_count(user):
    return LedgerEntry.objects.filter(wallet=user.wallet).count()


@override_settings(BILLS_PROVIDER="mock")
class AirtimePurchaseApiTests(TestCase):
    def setUp(self):
        self.user = make_user(balance=100_000)
        self.client = client_for(self.user)

    def buy(self, phone=GOOD, amount=20_000, key="key-1", network="mtn"):
        return self.client.post(
            "/api/v1/airtime/purchase/",
            {"network": network, "phone_number": phone, "amount": amount, "pin": TEST_PIN},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_success_debits_wallet(self):
        res = self.buy()
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()["status"], "success")
        self.assertEqual(balance(self.user), 80_000)
        self.assertEqual(ledger_count(self.user), 2)

    def test_missing_idempotency_key_rejected(self):
        res = self.client.post(
            "/api/v1/airtime/purchase/",
            {"network": "mtn", "phone_number": GOOD, "amount": 20_000, "pin": TEST_PIN},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(balance(self.user), 100_000)
        self.assertFalse(Transaction.objects.exists())

    def test_retry_with_same_key_charges_once(self):
        first = self.buy()
        second = self.buy()
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(balance(self.user), 80_000)
        self.assertEqual(Transaction.objects.count(), 1)

    def test_same_key_different_purchase_conflicts(self):
        self.buy()
        res = self.buy(amount=30_000)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(balance(self.user), 80_000)

    def test_same_key_is_per_user(self):
        self.buy()
        other = make_user(balance=50_000)
        res = client_for(other).post(
            "/api/v1/airtime/purchase/",
            {"network": "mtn", "phone_number": GOOD, "amount": 20_000, "pin": TEST_PIN},
            format="json",
            HTTP_IDEMPOTENCY_KEY="key-1",
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(balance(other), 30_000)

    def test_insufficient_funds_never_charges(self):
        res = self.buy(amount=200_000)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["status"], "failed")
        self.assertEqual(balance(self.user), 100_000)
        self.assertEqual(ledger_count(self.user), 1)

    def test_provider_rejection_refunds(self):
        res = self.buy(phone=REJECT)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(balance(self.user), 100_000)
        txn = Transaction.objects.get()
        refs = set(
            LedgerEntry.objects.filter(wallet=self.user.wallet).values_list(
                "reference", flat=True
            )
        )
        self.assertIn(f"{txn.id}:debit", refs)
        self.assertIn(f"{txn.id}:refund", refs)

    def test_timeout_holds_money(self):
        res = self.buy(phone=LATE_OK)
        self.assertEqual(res.status_code, 202)
        self.assertEqual(res.json()["status"], "processing")
        self.assertEqual(balance(self.user), 80_000)

    def test_provider_crash_holds_money(self):
        class Broken:
            name = "broken"

            def purchase(self, txn):
                raise RuntimeError("boom")

        with mock.patch("apps.airtime.services.get_provider", return_value=Broken()),                 self.assertLogs("apps.transactions.services", level="ERROR"):
            res = self.buy()
        self.assertEqual(res.status_code, 202)
        self.assertEqual(Transaction.objects.get().status, Transaction.Status.PROCESSING)
        self.assertEqual(balance(self.user), 80_000)

    def test_amount_validation(self):
        for amount in (4_900, 5_000_100, 10_050):
            res = self.buy(amount=amount, key=f"k-{amount}")
            self.assertEqual(res.status_code, 400)
        self.assertEqual(balance(self.user), 100_000)

    def test_invalid_phone_rejected(self):
        res = self.buy(phone="12345")
        self.assertEqual(res.status_code, 400)
        self.assertFalse(Transaction.objects.exists())


@override_settings(BILLS_PROVIDER="mock")
class DataPurchaseApiTests(TestCase):
    def setUp(self):
        self.user = make_user(balance=100_000)
        self.client = client_for(self.user)
        self.plan = DataPlan.objects.create(
            network="mtn", name="1GB", price=30_000, provider_code="mtn-1gb"
        )

    def test_price_comes_from_plan(self):
        res = self.client.post(
            "/api/v1/data/purchase/",
            {"plan_id": self.plan.id, "phone_number": GOOD, "amount": 1, "pin": TEST_PIN},
            format="json",
            HTTP_IDEMPOTENCY_KEY="d-1",
        )
        self.assertIn(res.status_code, (201, 202))
        self.assertEqual(res.json()["amount"], 30_000)
        self.assertEqual(balance(self.user), 70_000)

    def test_inactive_plan_not_sold(self):
        DataPlan.objects.filter(pk=self.plan.pk).update(is_active=False)
        res = self.client.post(
            "/api/v1/data/purchase/",
            {"plan_id": self.plan.id, "phone_number": GOOD, "pin": TEST_PIN},
            format="json",
            HTTP_IDEMPOTENCY_KEY="d-2",
        )
        self.assertEqual(res.status_code, 404)
        self.assertEqual(balance(self.user), 100_000)


class TransactionApiTests(TestCase):
    @override_settings(BILLS_PROVIDER="mock")
    def test_users_only_see_their_own_transactions(self):
        alice = make_user(balance=50_000)
        bob = make_user(balance=50_000)
        txn = buy_airtime(
            user=alice, network="mtn", phone_number=GOOD, amount=10_000, idempotency_key="a"
        )

        self.assertEqual(client_for(alice).get(f"/api/v1/transactions/{txn.id}/").status_code, 200)
        self.assertEqual(client_for(bob).get(f"/api/v1/transactions/{txn.id}/").status_code, 404)
        self.assertEqual(client_for(bob).get("/api/v1/transactions/").json()["count"], 0)


    @override_settings(BILLS_PROVIDER="mock")
    def test_list_filters_by_type(self):
        user = make_user(balance=50_000)
        buy_airtime(user=user, network="mtn", phone_number=GOOD, amount=10_000, idempotency_key="f-1")
        client = client_for(user)

        self.assertEqual(client.get("/api/v1/transactions/?type=airtime").json()["count"], 1)
        self.assertEqual(client.get("/api/v1/transactions/?type=data").json()["count"], 0)
        self.assertEqual(client.get("/api/v1/transactions/?type=nonsense").json()["count"], 1)

class SettleTests(TestCase):
    def setUp(self):
        self.user = make_user(balance=50_000)

    def processing_txn(self):
        return process_purchase(
            user=self.user,
            type=Transaction.Type.AIRTIME,
            amount=10_000,
            idempotency_key="s-1",
            recipient=GOOD,
            provider_name="test",
            provider_call=lambda txn: ProviderResult("unknown"),
        )

    def test_refund_happens_once(self):
        txn = self.processing_txn()
        settle(txn.id, ProviderResult(REJECTED, message="no"))
        settle(txn.id, ProviderResult(REJECTED, message="no"))
        self.assertEqual(balance(self.user), 50_000)
        self.assertEqual(ledger_count(self.user), 3)

    def test_final_state_is_not_overwritten(self):
        txn = self.processing_txn()
        settle(txn.id, ProviderResult(OK, reference="r"))
        settle(txn.id, ProviderResult(REJECTED, message="late"))
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.SUCCESS)
        self.assertEqual(balance(self.user), 40_000)

    def test_settle_does_not_touch_pending(self):
        txn = Transaction.objects.create(
            user=self.user,
            wallet=self.user.wallet,
            type=Transaction.Type.AIRTIME,
            amount=10_000,
            idempotency_key="p",
            recipient=GOOD,
        )
        settle(txn.id, ProviderResult(REJECTED))
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.PENDING)
        self.assertEqual(balance(self.user), 50_000)


@override_settings(BILLS_PROVIDER="mock")
class ReconciliationTests(TestCase):
    def setUp(self):
        self.user = make_user(balance=100_000)

    def buy(self, phone, key):
        return buy_airtime(
            user=self.user, network="mtn", phone_number=phone, amount=20_000, idempotency_key=key
        )

    def reconcile(self, min_age=0):
        out = StringIO()
        call_command("reconcile_transactions", "--min-age", str(min_age), stdout=out, stderr=StringIO())
        return out.getvalue()

    def test_late_success_and_late_failure(self):
        ok = self.buy(LATE_OK, "r-1")
        bad = self.buy(LATE_FAIL, "r-2")
        self.assertEqual(balance(self.user), 60_000)

        self.reconcile()
        ok.refresh_from_db()
        bad.refresh_from_db()
        self.assertEqual(ok.status, Transaction.Status.SUCCESS)
        self.assertEqual(bad.status, Transaction.Status.FAILED)
        self.assertEqual(balance(self.user), 80_000)

        self.reconcile()
        self.assertEqual(balance(self.user), 80_000)

    def test_min_age_respected(self):
        txn = self.buy(LATE_FAIL, "r-3")
        self.reconcile(min_age=5)
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.PROCESSING)

        Transaction.objects.filter(pk=txn.pk).update(
            updated_at=timezone.now() - timedelta(minutes=10)
        )
        self.reconcile(min_age=5)
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.FAILED)
        self.assertEqual(balance(self.user), 100_000)

    def test_abandoned_pending_is_expired_without_charge(self):
        txn = Transaction.objects.create(
            user=self.user,
            wallet=self.user.wallet,
            type=Transaction.Type.AIRTIME,
            amount=20_000,
            idempotency_key="abandoned",
            recipient=GOOD,
        )
        self.reconcile(min_age=5)
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.PENDING)

        Transaction.objects.filter(pk=txn.pk).update(
            updated_at=timezone.now() - timedelta(minutes=10)
        )
        output = self.reconcile(min_age=5)
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.FAILED)
        self.assertIn("Expired 1", output)
        self.assertEqual(balance(self.user), 100_000)

    def test_expired_pending_is_not_charged_on_retry(self):
        txn = Transaction.objects.create(
            user=self.user,
            wallet=self.user.wallet,
            type=Transaction.Type.AIRTIME,
            amount=20_000,
            idempotency_key="late-retry",
            recipient=GOOD,
            metadata={"network": "mtn"},
        )
        expire_pending(txn.id)
        again = self.buy(GOOD, "late-retry")
        self.assertEqual(again.id, txn.id)
        self.assertEqual(again.status, Transaction.Status.FAILED)
        self.assertEqual(balance(self.user), 100_000)


@override_settings(BILLS_PROVIDER="mock")
class PurchaseConcurrencyTests(TransactionTestCase):
    def run_parallel(self, count, target):
        barrier = threading.Barrier(count)
        results = []

        def worker(i):
            try:
                barrier.wait()
                results.append(target(i))
            finally:
                connection.close()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return results

    def test_parallel_purchases_never_overspend(self):
        user = make_user(balance=100_000)
        results = self.run_parallel(
            10,
            lambda i: buy_airtime(
                user=user, network="mtn", phone_number=GOOD, amount=20_000, idempotency_key=f"c-{i}"
            ).status,
        )
        self.assertEqual(results.count(Transaction.Status.SUCCESS), 5)
        self.assertEqual(results.count(Transaction.Status.FAILED), 5)
        self.assertEqual(balance(user), 0)

    def test_parallel_retries_with_same_key_charge_once(self):
        user = make_user(balance=100_000)
        calls = []

        class Counting:
            name = "counting"

            def purchase(self, txn):
                calls.append(txn.id)
                return ProviderResult(OK, reference="x")

        with mock.patch("apps.airtime.services.get_provider", return_value=Counting()):
            results = self.run_parallel(
                6,
                lambda i: buy_airtime(
                    user=user, network="mtn", phone_number=GOOD, amount=20_000, idempotency_key="same"
                ).id,
            )

        self.assertEqual(len(set(results)), 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(balance(user), 80_000)
        self.assertEqual(Transaction.objects.count(), 1)


@override_settings(BILLS_PROVIDER="mock")
class TransactionPinTests(TestCase):
    def setUp(self):
        self.user = make_user(balance=100_000)
        self.client = client_for(self.user)

    def buy(self, pin, key):
        return self.client.post(
            "/api/v1/airtime/purchase/",
            {"network": "mtn", "phone_number": GOOD, "amount": 20_000, "pin": pin},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_wrong_pin_never_charges(self):
        res = self.buy("0000", "pin-1")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["code"], "pin_invalid")
        self.assertEqual(res.json()["attempts_left"], 4)
        self.assertEqual(balance(self.user), 100_000)
        self.assertFalse(Transaction.objects.exists())

    def test_right_pin_after_wrong_one_still_pays(self):
        self.buy("0000", "pin-1")
        res = self.buy(TEST_PIN, "pin-1")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(balance(self.user), 80_000)

    def test_five_wrong_pins_lock_even_the_right_one(self):
        for attempt in range(5):
            self.buy("0000", f"pin-{attempt}")
        res = self.buy(TEST_PIN, "pin-ok")
        self.assertEqual(res.json()["code"], "pin_locked")
        self.assertEqual(balance(self.user), 100_000)

    def test_resetting_pin_unlocks(self):
        for attempt in range(5):
            self.buy("0000", f"pin-{attempt}")
        reset = self.client.post(
            "/api/v1/auth/pin/", {"password": "Sturdy-Pass-123", "pin": "7395"}, format="json"
        )
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(self.buy("7395", "pin-new").status_code, 201)

    def test_user_without_pin_is_told_to_set_one(self):
        self.user.transaction_pin = ""
        self.user.save(update_fields=["transaction_pin"])
        res = self.buy(TEST_PIN, "pin-none")
        self.assertEqual(res.json()["code"], "pin_not_set")

    def test_setting_pin_needs_the_password(self):
        res = self.client.post("/api/v1/auth/pin/", {"password": "wrong", "pin": "4826"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("password", res.json())

    def test_weak_pin_rejected(self):
        res = self.client.post(
            "/api/v1/auth/pin/", {"password": "Sturdy-Pass-123", "pin": "1111"}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("pin", res.json())

    def test_me_reports_has_pin(self):
        self.assertTrue(self.client.get("/api/v1/auth/me/").json()["has_pin"])
