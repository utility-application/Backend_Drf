from dataclasses import field
from rest_framework import serializers 

from .models import Wallet

class WalletSerializer(serializers.ModelSerializer):
    balance_naira = serializers.SerializerMethodField()

    class Meta :
        model = Wallet
        fields = ("id", "balance", "balance_naira", "currency","status", "created_at")
        read_only_fields = fields

    def get_balance_naira(self,obj):
        return f"{obj.balance_naira:.2f}"