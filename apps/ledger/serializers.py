from rest_framework import serializers


from .models import LedgerEntry

class LedgerEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = LedgerEntry
        fields = (
            "id",
            "direction",
            "amount",
            "balance_before",
            "balance_after",
            "reference",
            "description",
            "created_at",
        )
        read_only_fields = fields