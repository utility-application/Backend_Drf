from rest_framework import serializers

from apps.common.phone import normalize_phone

from .models import DataPlan


class DataPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataPlan
        fields = ("id", "network", "name", "price", "price_naira")
        read_only_fields = fields


class DataPurchaseSerializer(serializers.Serializer):
    # No amount field on purpose: the price comes from the plan.
    plan_id = serializers.CharField(max_length=50)
    phone_number = serializers.CharField(max_length=20)

    def validate_phone_number(self, value):
        return normalize_phone(value)