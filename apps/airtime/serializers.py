from rest_framework import serializers

from apps.common.phone import normalize_phone

NETWORKS = ["mtn", "airtel", "glo", "9mobile"]


class AirtimePurchaseSerializer(serializers.Serializer):
    network = serializers.ChoiceField(choices=NETWORKS)
    phone_number = serializers.CharField(max_length=20)
    
    amount = serializers.IntegerField(min_value=5_000, max_value=5_000_000)

    def validate_phone_number(self, value):
        return normalize_phone(value)

    def validate_amount(self, value):
        if value % 100 != 0:
            raise serializers.ValidationError("Amount must be a whole number of naira.")
        return value