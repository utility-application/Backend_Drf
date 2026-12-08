from django.urls import path

from .views import DataPurchaseView, PlanListView

urlpatterns = [
    path("plans/", PlanListView.as_view(), name="data-plans"),
    path("purchase/", DataPurchaseView.as_view(), name="data-purchase"),
]