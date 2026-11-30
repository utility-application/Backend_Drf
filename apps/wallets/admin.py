from django.contrib import admin

from .models import Wallet


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ("user", "balance_naira", "currency", "status", "created_at")
    list_filter = ("status", "currency")
    search_fields = ("user__email",)
    readonly_fields = ("user", "balance", "currency", "created_at", "updated_at")

    def has_add_permission(self, request):
        # Wallets are created by code, never by hand.
        return False

    def has_delete_permission(self, request, obj=None):
        return False