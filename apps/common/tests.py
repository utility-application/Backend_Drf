from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.common.testing import make_user
from apps.wallets.models import Wallet


class BaseModelTests(TestCase):
    def test_ids_are_prefixed(self):
        user = make_user()
        self.assertTrue(user.id.startswith("usr_"))
        self.assertTrue(user.wallet.id.startswith("wal_"))

    def test_updated_at_moves_on_save(self):
        wallet = make_user().wallet
        past = timezone.now() - timedelta(hours=1)
        Wallet.objects.filter(pk=wallet.pk).update(updated_at=past)
        wallet.refresh_from_db()
        wallet.save(update_fields=["status", "updated_at"])
        wallet.refresh_from_db()
        self.assertGreater(wallet.updated_at, past + timedelta(minutes=59))
        self.assertLess(wallet.created_at, wallet.updated_at)
