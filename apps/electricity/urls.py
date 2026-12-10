from django.urls import path

from .views import DiscoListView, ElectricityPurchaseView, VerifyMeterView

urlpatterns = [
    path("discos/", DiscoListView.as_view(), name="electricity-discos"),
    path("verify/", VerifyMeterView.as_view(), name="electricity-verify"),
    path("purchase/", ElectricityPurchaseView.as_view(), name="electricity-purchase"),
]