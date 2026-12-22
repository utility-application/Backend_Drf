import threading

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from apps.common.testing import client_for, make_user
from apps.ledger.models import LedgerEntry
from apps.wallets.models import Wallet
from apps.wallets.services import (
    InsufficientFunds,
    WalletFrozen,
    credit_wallet,
    debit_wallet,
)


class WalletServiceTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.wallet = self.user.wallet

    def test_wallet_created_for_new_user(self):
        self.assertEqual(self.wallet.balance, 0)
        self.assertEqual(self.wallet.currency, "NGN")
        self.assertEqual(self.wallet.status, Wallet.Status.ACTIVE)

    def test_credit_and_debit_write_ledger(self):
        credit_wallet(self.wallet.id, 10_000, "ref-1")
        entry = debit_wallet(self.wallet.id, 3_000, "ref-2")
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, 7_000)
        self.assertEqual(entry.balance_before, 10_000)
        self.assertEqual(entry.balance_after, 7_000)
        self.assertEqual(entry.sequence, 2)
        self.assertEqual(entry.direction, LedgerEntry.Direction.DEBIT)

    def test_same_reference_applies_once(self):
        first = credit_wallet(self.wallet.id, 5_000, "dup")
        second = credit_wallet(self.wallet.id, 5_000, "dup")
        self.wallet.refresh_from_db()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(self.wallet.balance, 5_000)
        self.assertEqual(LedgerEntry.objects.filter(wallet=self.wallet).count(), 1)

    def test_debit_beyond_balance_rejected(self):
        credit_wallet(self.wallet.id, 1_000, "ref-1")
        with self.assertRaises(InsufficientFunds):
            debit_wallet(self.wallet.id, 1_001, "ref-2")
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, 1_000)
        self.assertEqual(LedgerEntry.objects.filter(wallet=self.wallet).count(), 1)

    def test_frozen_wallet_blocks_debit_but_allows_credit(self):
        credit_wallet(self.wallet.id, 1_000, "ref-1")
        Wallet.objects.filter(pk=self.wallet.pk).update(status=Wallet.Status.FROZEN)
        with self.assertRaises(WalletFrozen):
            debit_wallet(self.wallet.id, 500, "ref-2")
        credit_wallet(self.wallet.id, 500, "ref-3")
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, 1_500)

    def test_invalid_amounts_rejected(self):
        for amount in (0, -100, 10.5, "100"):
            with self.assertRaises(ValueError):
                credit_wallet(self.wallet.id, amount, f"bad-{amount}")
        self.assertEqual(LedgerEntry.objects.count(), 0)

    def test_ledger_entries_are_immutable(self):
        entry = credit_wallet(self.wallet.id, 1_000, "ref-1")
        entry.amount = 999_999
        with self.assertRaises(ValueError):
            entry.save()
        with self.assertRaises(ValueError):
            entry.delete()

    def test_database_refuses_negative_balance(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Wallet.objects.filter(pk=self.wallet.pk).update(balance=-1)

    def test_balance_matches_ledger(self):
        credit_wallet(self.wallet.id, 50_000, "a")
        debit_wallet(self.wallet.id, 12_300, "b")
        credit_wallet(self.wallet.id, 700, "c")
        debit_wallet(self.wallet.id, 38_400, "d")
        self.wallet.refresh_from_db()
        entries = list(LedgerEntry.objects.filter(wallet=self.wallet).order_by("sequence"))
        total = sum(
            e.amount if e.direction == LedgerEntry.Direction.CREDIT else -e.amount
            for e in entries
        )
        self.assertEqual(total, self.wallet.balance)
        for prev, nxt in zip(entries, entries[1:]):
            self.assertEqual(prev.balance_after, nxt.balance_before)


class WalletApiTests(TestCase):
    def test_wallet_and_ledger_are_scoped_to_user(self):
        alice = make_user(balance=10_000)
        make_user(balance=99_000)
        client = client_for(alice)

        wallet = client.get("/api/v1/wallet/").json()
        self.assertEqual(wallet["balance"], 10_000)

        ledger = client.get("/api/v1/wallet/ledger/").json()
        self.assertEqual(ledger["count"], 1)
        self.assertEqual(ledger["results"][0]["amount"], 10_000)

    def test_requires_authentication(self):
        from rest_framework.test import APIClient

        self.assertEqual(APIClient().get("/api/v1/wallet/").status_code, 401)


class WalletConcurrencyTests(TransactionTestCase):
    def test_parallel_debits_never_overspend(self):
        wallet = make_user(balance=50_000).wallet
        barrier = threading.Barrier(10)
        outcomes = []

        def worker(i):
            try:
                barrier.wait()
                debit_wallet(wallet.id, 10_000, f"par-{i}")
                outcomes.append("ok")
            except InsufficientFunds:
                outcomes.append("insufficient")
            finally:
                connection.close()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        wallet.refresh_from_db()
        self.assertEqual(outcomes.count("ok"), 5)
        self.assertEqual(outcomes.count("insufficient"), 5)
        self.assertEqual(wallet.balance, 0)
        sequences = list(
            LedgerEntry.objects.filter(wallet=wallet)
            .order_by("sequence")
            .values_list("sequence", flat=True)
        )
        self.assertEqual(sequences, list(range(1, 7)))
