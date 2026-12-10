from django.contrib import admin

from .models import CablePlan


@admin.register(CablePlan)
class CablePlanAdmin(admin.ModelAdmin):
    list_display = ("provider", "name", "price_naira", "provider_code", "is_active")
    list_filter = ("provider", "is_active")
    search_fields = ("name", "provider_code")
    list_editable = ("is_active",)
    actions = ["activate_selected", "deactivate_selected"]

    @admin.action(description="Activate selected plans")
    def activate_selected(self, request, queryset):
        count = queryset.update(is_active=True)
        self.message_user(request, f"{count} plans activated.")

    @admin.action(description="Deactivate selected plans")
    def deactivate_selected(self, request, queryset):
        count = queryset.update(is_active=False)
        self.message_user(request, f"{count} plans deactivated.")