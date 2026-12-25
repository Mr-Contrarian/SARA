from django.contrib import admin

from .models import WorkOrderRule


@admin.register(WorkOrderRule)
class WorkOrderRuleAdmin(admin.ModelAdmin):
    list_display = ("id", "site", "subsystem", "frequency", "scope_buildings", "client_wo", "contractor_wo",
                    "valid_from", "valid_to", "billable", "billing_mode")
    list_filter = ("site", "subsystem", "frequency", "billing_mode")
