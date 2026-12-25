from django.contrib import admin

from .models import CopyAsset, SheetTemplate, TemplateField, WorkbookCopy


class TemplateFieldInline(admin.TabularInline):
    model = TemplateField
    extra = 0


@admin.register(SheetTemplate)
class SheetTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "contract", "version", "active")
    inlines = [TemplateFieldInline]


@admin.register(WorkbookCopy)
class WorkbookCopyAdmin(admin.ModelAdmin):
    list_display = ("round", "copy_number", "version", "status")


admin.site.register(TemplateField)
admin.site.register(CopyAsset)
