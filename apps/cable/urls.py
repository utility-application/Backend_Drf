from django.urls import path

from .views import CablePurchaseView, PlanListView, VerifyCardView

urlpatterns = [
    path("plans/", PlanListView.as_view(), name="cable-plans"),
    path("verify/", VerifyCardView.as_view(), name="cable-verify"),
    path("purchase/", CablePurchaseView.as_view(), name="cable-purchase"),
]