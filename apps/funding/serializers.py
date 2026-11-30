from rest_framework import serializers

from .models import FundingRequest


class InitiateFundingSerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=10_000, max_value=50_000_000)


class FundingRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = FundingRequest
        fields = ("id", "amount", "status", "checkout_url", "status_message", "created_at")
        read_only_fields = fields