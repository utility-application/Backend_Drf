from django.db import models

from apps.common.models import BaseModel


class CablePlan(BaseModel):
    id_prefix = "cpl"

    class Provider(models.TextChoices):
        DSTV = "dstv", "DStv"
        GOTV = "gotv", "GOtv"
        STARTIMES = "startimes", "StarTimes"

    provider = models.CharField(max_length=20, choices=Provider.choices)
    name = models.CharField(max_length=100)  
    price = models.BigIntegerField()  
    provider_code = models.CharField(max_length=50)  
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["provider", "price"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price__gt=0),
                name="cableplan_price_positive",
            ),
            models.UniqueConstraint(
                fields=["provider", "provider_code"],
                name="cableplan_unique_code_per_provider",
            ),
        ]

    @property
    def price_naira(self):
        return f"{self.price / 100:.2f}"

    def __str__(self):
        return f"{self.provider} {self.name} ({self.price_naira})"