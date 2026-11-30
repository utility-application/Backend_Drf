from django.shortcuts import get_object_or_404
from rest_framework import generics

from apps.ledger.models import LedgerEntry
from apps.ledger.serializers import LedgerEntrySerializer

from .models import Wallet
from .serializers import WalletSerializer


class WalletView(generics.RetrieveAPIView):
    serializer_class = WalletSerializer

    def get_object(self):
       
        return get_object_or_404(Wallet, user=self.request.user)


class LedgerListView(generics.ListAPIView):
    serializer_class = LedgerEntrySerializer

    def get_queryset(self):
        
        return LedgerEntry.objects.filter(wallet__user=self.request.user)