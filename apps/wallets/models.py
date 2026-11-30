from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class Wallet(BaseModel):
    id_prefix = "wal"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        FROZEN = "frozen", "Frozen"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="wallet",
    )
    balance = models.BigIntegerField(default=0)
    currency = models.CharField(max_length=3, default="NGN")
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ACTIVE
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(balance__gte=0),
                name="wallet_balance_non_negative",
            ),
        ]

    @property
    def balance_naira(self):
        return Decimal(self.balance) / 100

    def __str__(self):
        return f"{self.user.email} - {self.balance_naira:,.2f} {self.currency}"