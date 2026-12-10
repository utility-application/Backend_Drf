from django.urls import path

from .views import (
    FundingDetailView,
    FundingListView,
    InitiateFundingView,
    WebhookView,
)

urlpatterns = [
    path("", FundingListView.as_view(), name="funding-list"),
    path("initiate/", InitiateFundingView.as_view(), name="funding-initiate"),
    path("webhook/", WebhookView.as_view(), name="funding-webhook"),
    path("<str:pk>/", FundingDetailView.as_view(), name="funding-detail"),
]