from django.contrib import admin

from .models import BillingLine


@admin.register(BillingLine)
class BillingLineAdmin(admin.ModelAdmin):
    """Read only: a billing line is evidence, edited by nobody (brief 13.3)."""

    list_display = ("round", "kind", "client_wo", "asset_ref", "class_name", "frequency_code", "qty", "unit_price",
                    "total", "exported_at")
    list_filter = ("kind", "round")
    search_fields = ("asset_ref", "client_wo", "contractor_wo")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
