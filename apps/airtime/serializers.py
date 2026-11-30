import re

from rest_framework import serializers

NETWORKS = ["mtn", "airtel", "glo", "9mobile"]


class AirtimePurchaseSerializer(serializers.Serializer):
    network = serializers.ChoiceField(choices=NETWORKS)
    phone_number = serializers.CharField(max_length=20)
    amount = serializers.IntegerField(min_value=5_000, max_value=5_000_000)

    def validate_phone_number(self, value):
        digits = re.sub(r"[\s-]", "", value)
        if digits.startswith("+234"):
            digits = "0" + digits[4:]
        elif digits.startswith("234") and len(digits) == 13:
            digits = "0" + digits[3:]
        if not re.fullmatch(r"0[789][01]\d{8}", digits):
            raise serializers.ValidationError("Enter a valid Nigerian phone number.")
        return digits