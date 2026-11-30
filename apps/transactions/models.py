from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class Transaction(BaseModel):
    id_prefix = "txn"

    class Type(models.TextChoices):
        AIRTIME = "airtime", "Airtime"
        DATA = "data", "Data"
        ELECTRICITY = "electricity", "Electricity"
        CABLE = "cable", "Cable TV"
        FUNDING = "funding", "Wallet funding"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"  # created, wallet not yet debited
        PROCESSING = "processing", "Processing"  # debited, waiting on the provider
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"  # failed, and any debit has been refunded

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="transactions"
    )
    wallet = models.ForeignKey(
        "wallets.Wallet", on_delete=models.PROTECT, related_name="transactions"
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    # Kobo, always positive.
    amount = models.BigIntegerField()
    # Supplied by the client so a retried request can't charge twice.
    idempotency_key = models.CharField(max_length=100)
    # Phone number, meter number, smartcard number and so on.
    recipient = models.CharField(max_length=50, blank=True)
    provider = models.CharField(max_length=50, blank=True)
    provider_reference = models.CharField(max_length=100, blank=True)
    status_message = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "idempotency_key"],
                name="txn_unique_idempotency_key_per_user",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="txn_amount_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.id} {self.type} {self.status}"