from django.contrib import admin

from .models import CompletedColumn, CompletedMapping, CompletedValueMap


class ColumnInline(admin.TabularInline):
    model = CompletedColumn
    extra = 0


class ValueInline(admin.TabularInline):
    model = CompletedValueMap
    extra = 0


@admin.register(CompletedMapping)
class CompletedMappingAdmin(admin.ModelAdmin):
    list_display = ("name", "client", "heading_row", "site_ref_heading")
    inlines = [ColumnInline, ValueInline]
