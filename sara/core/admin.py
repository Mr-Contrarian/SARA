from django.contrib import admin

from . import models


class ReadOnlyAdmin(admin.ModelAdmin):
    """Records nobody edits by hand: the audit log and the help topics (rebuilt by sync_help)."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.AuditEntry)
class AuditEntryAdmin(ReadOnlyAdmin):
    list_display = ("at", "user", "action", "model", "object_id")
    list_filter = ("action", "model")
    search_fields = ("model", "object_id")


@admin.register(models.HelpTopic)
class HelpTopicAdmin(ReadOnlyAdmin):
    list_display = ("key", "page", "anchor", "title")
    search_fields = ("key", "title")


@admin.register(models.Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ("asset_ref", "description", "site", "location", "asset_class", "status")
    list_filter = ("status", "site", "asset_class__subsystem")
    search_fields = ("asset_ref", "description", "serial", "barcode")
    readonly_fields = ("asset_ref",)


@admin.register(models.Contract)
class ContractAdmin(admin.ModelAdmin):
    list_display = ("number", "name", "client", "status", "start_date", "end_date")
    list_filter = ("status", "client")


class SeverityLevelInline(admin.TabularInline):
    model = models.SeverityLevel
    extra = 0


@admin.register(models.SeverityScale)
class SeverityScaleAdmin(admin.ModelAdmin):
    list_display = ("name", "contract", "is_preset", "source_preset")
    inlines = [SeverityLevelInline]


@admin.register(models.Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("site", "building", "level", "area")
    list_filter = ("site",)


@admin.register(models.AssetClass)
class AssetClassAdmin(admin.ModelAdmin):
    list_display = ("name", "subsystem", "requires_barcode", "billable", "rate_variant_required")
    list_filter = ("subsystem",)


@admin.register(models.Round)
class RoundAdmin(admin.ModelAdmin):
    list_display = ("site", "period_label", "status", "planned_start", "planned_end")
    list_filter = ("status", "site")


@admin.register(models.Defect)
class DefectAdmin(admin.ModelAdmin):
    list_display = ("id", "description", "severity", "status", "needs_inspection")
    list_filter = ("status", "needs_inspection")


admin.site.register(models.Client)
admin.site.register(models.Site)
admin.site.register(models.Subsystem)
admin.site.register(models.Frequency)
admin.site.register(models.Manufacturer)
admin.site.register(models.Technician)
admin.site.register(models.SeverityLevel)
admin.site.register(models.UserProfile)
