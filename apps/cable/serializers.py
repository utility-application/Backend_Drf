import re

from rest_framework import serializers

from .models import CablePlan

PROVIDERS = ["dstv", "gotv", "startimes"]


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = CablePlan
        fields = ("id", "provider", "name", "price", "price_naira")
        read_only_fields = fields


class CardSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=PROVIDERS)
    smartcard_number = serializers.CharField(max_length=20)

    def validate_smartcard_number(self, value):
        digits = re.sub(r"[\s-]", "", value)
        if not re.fullmatch(r"\d{10,11}", digits):
            raise serializers.ValidationError("Enter a valid smartcard number (10 or 11 digits).")
        return digits


class CablePurchaseSerializer(CardSerializer):
    action = serializers.ChoiceField(choices=["renew", "change"])
    plan_id = serializers.CharField(required=False, allow_blank=True, max_length=50)
    
    expected_amount = serializers.IntegerField(min_value=1)

    def validate(self, attrs):
        if attrs["action"] == "change" and not attrs.get("plan_id"):
            raise serializers.ValidationError({"plan_id": "Choose a bouquet."})
        return attrs