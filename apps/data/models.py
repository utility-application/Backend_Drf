from django.db import models

from apps.common.models import BaseModel


class DataPlan(BaseModel):
    id_prefix = "pln"

    class Network(models.TextChoices):
        MTN = "mtn", "MTN"
        AIRTEL = "airtel", "Airtel"
        GLO = "glo", "Glo"
        NINE_MOBILE = "9mobile", "9mobile"

    network = models.CharField(max_length=10, choices=Network.choices)
    name = models.CharField(max_length=100)  
    price = models.BigIntegerField()  
    provider_code = models.CharField(max_length=50)  
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["network", "price"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price__gt=0),
                name="dataplan_price_positive",
            ),
            models.UniqueConstraint(
                fields=["network", "provider_code"],
                name="dataplan_unique_code_per_network",
            ),
        ]

    @property
    def price_naira(self):
        return f"{self.price / 100:.2f}"

    def __str__(self):
        return f"{self.network} {self.name} ({self.price_naira})"