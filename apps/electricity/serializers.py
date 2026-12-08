import re

from rest_framework import serializers

from .discos import DISCOS

METER_TYPES = ["prepaid", "postpaid"]


class MeterSerializer(serializers.Serializer):
    disco = serializers.ChoiceField(choices=list(DISCOS))
    meter_number = serializers.CharField(max_length=20)
    meter_type = serializers.ChoiceField(choices=METER_TYPES)

    def validate_meter_number(self, value):
        digits = re.sub(r"[\s-]", "", value)
        if not re.fullmatch(r"\d{10,13}", digits):
            raise serializers.ValidationError("Enter a valid meter number (10 to 13 digits).")
        return digits


class ElectricityPurchaseSerializer(MeterSerializer):
    
    amount = serializers.IntegerField(min_value=50_000, max_value=20_000_000)

    def validate_amount(self, value):
        if value % 100 != 0:
            raise serializers.ValidationError("Amount must be a whole number of naira.")
        return value