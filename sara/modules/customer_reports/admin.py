from django.contrib import admin

from .models import CustomerTemplate, TemplateColumn, TemplateFill, TemplateHeaderCell


class HeaderInline(admin.TabularInline):
    model = TemplateHeaderCell
    extra = 0


class ColumnInline(admin.TabularInline):
    model = TemplateColumn
    extra = 0


@admin.register(CustomerTemplate)
class CustomerTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "client", "kind", "version", "active")
    list_filter = ("kind", "active")
    inlines = [HeaderInline, ColumnInline]


@admin.register(TemplateFill)
class TemplateFillAdmin(admin.ModelAdmin):
    list_display = ("template", "template_version", "user", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
