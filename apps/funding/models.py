from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class FundingRequest(BaseModel):
    id_prefix = "fnd"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"
        REVIEW = "review", "Needs review"  

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="funding_requests"
    )
    wallet = models.ForeignKey(
        "wallets.Wallet", on_delete=models.PROTECT, related_name="funding_requests"
    )
    amount = models.BigIntegerField() 
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    provider = models.CharField(max_length=50, blank=True)
    provider_reference = models.CharField(max_length=100, blank=True)
    checkout_url = models.TextField(blank=True)
    status_message = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="funding_amount_positive",
            ),
        ]

    def __str__(self):
        return f"{self.id} {self.status} {self.amount}"