from django.contrib import admin

from .models import ContractLabourRate, LabourClass, LabourRole, RateLine, WorkType


@admin.register(RateLine)
class RateLineAdmin(admin.ModelAdmin):
    list_display = ("contract", "kind", "asset_class", "frequency", "variant", "unit_price", "sor_code")
    list_filter = ("kind", "contract", "frequency")


class LabourRoleInline(admin.TabularInline):
    model = LabourRole
    extra = 0


@admin.register(LabourClass)
class LabourClassAdmin(admin.ModelAdmin):
    inlines = [LabourRoleInline]


admin.site.register(LabourRole)
admin.site.register(WorkType)
admin.site.register(ContractLabourRate)
