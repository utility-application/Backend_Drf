from rest_framework import serializers

from .models import Transaction


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = (
            "id",
            "type",
            "status",
            "amount",
            "recipient",
            "provider",
            "status_message",
            "metadata",
            "created_at",
        )
        read_only_fields = fields