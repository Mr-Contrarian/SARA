from django.contrib import admin

from .models import HeldRow, ImportAlias, ImportColumn, ImportMapping, ImportRun


class ColumnInline(admin.TabularInline):
    model = ImportColumn
    extra = 0


class AliasInline(admin.TabularInline):
    model = ImportAlias
    extra = 0


@admin.register(ImportMapping)
class ImportMappingAdmin(admin.ModelAdmin):
    list_display = ("name", "client", "heading_row", "gap_text")
    inlines = [ColumnInline, AliasInline]


@admin.register(ImportRun)
class ImportRunAdmin(admin.ModelAdmin):
    list_display = ("file_name", "site", "user", "status", "created_at")
    list_filter = ("status",)


@admin.register(HeldRow)
class HeldRowAdmin(admin.ModelAdmin):
    list_display = ("run", "number", "class_text", "state")
    list_filter = ("state",)
