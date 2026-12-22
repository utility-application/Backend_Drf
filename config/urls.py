from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/wallet/", include("apps.wallets.urls")),
    path("api/v1/transactions/", include("apps.transactions.urls")),
    path("api/v1/airtime/", include("apps.airtime.urls")),
    path("api/v1/data/", include("apps.data.urls")),
    path("api/v1/funding/", include("apps.funding.urls")),
    path("api/v1/electricity/", include("apps.electricity.urls")),
    path("api/v1/cable/", include("apps.cable.urls")),
]