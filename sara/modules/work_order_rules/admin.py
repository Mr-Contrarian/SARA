from django.contrib import admin

from .models import WorkOrderRule


@admin.register(WorkOrderRule)
class WorkOrderRuleAdmin(admin.ModelAdmin):
    list_display = ("id", "site", "class_group", "frequency", "scope_level1", "client_wo", "contractor_wo",
                    "valid_from", "valid_to", "billable", "billing_mode")
    list_filter = ("site", "class_group", "frequency", "billing_mode")
