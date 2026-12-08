from django.db import models

from apps.common.models import BaseModel


class LedgerEntry(BaseModel):
    id_prefix = "led"

    class Direction(models.TextChoices):
        CREDIT = "credit", "Credit"
        DEBIT = "debit", "Debit"

    wallet = models.ForeignKey(
        "wallets.Wallet",
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    
    sequence = models.BigIntegerField(default=0)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    
    amount = models.BigIntegerField()
    balance_before = models.BigIntegerField()
    balance_after = models.BigIntegerField()
    reference = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        
        ordering = ["-created_at", "-sequence"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="ledger_amount_positive",
            ),
            models.UniqueConstraint(
                fields=["wallet", "reference"],
                name="ledger_unique_reference_per_wallet",
            ),
            models.UniqueConstraint(
                fields=["wallet", "sequence"],
                condition=models.Q(sequence__gt=0),
                name="ledger_unique_sequence_per_wallet",
            ),
        ]
        indexes = [
            models.Index(fields=["wallet", "-created_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Ledger entries are immutable and cannot be edited.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Ledger entries cannot be deleted.")

    def __str__(self):
        return f"{self.direction} {self.amount} on {self.wallet_id}"