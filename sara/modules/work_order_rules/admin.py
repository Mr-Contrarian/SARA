from django import forms
from django.contrib import admin

from .models import WorkOrderRule


class WorkOrderRuleForm(forms.ModelForm):
    class Meta:
        model = WorkOrderRule
        fields = "__all__"

    def clean(self):
        # Many-to-many links are not on the instance yet, so hand the form's links to model.clean().
        self.instance._pending_scope = list(self.cleaned_data.get("scope_locations") or [])
        try:
            return super().clean()
        finally:
            if self.errors:
                self.instance._pending_scope = None


@admin.register(WorkOrderRule)
class WorkOrderRuleAdmin(admin.ModelAdmin):
    form = WorkOrderRuleForm
    list_display = ("id", "contract", "site", "class_group", "frequency", "scope", "client_wo", "contractor_wo",
                    "valid_from", "valid_to", "billable", "billing_mode")
    list_filter = ("contract", "site", "class_group", "frequency", "billing_mode")
    filter_horizontal = ("scope_locations",)

    @admin.display(description="Scope")
    def scope(self, obj):
        return ", ".join(str(n) for n in obj.scope_locations.all()) or "Whole site"
