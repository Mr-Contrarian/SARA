from django import forms
from django.contrib import admin

from . import api
from .models import CopyAsset, SheetTemplate, TemplateField, WorkbookCopy


class TemplateFieldForm(forms.ModelForm):
    """`key` is a select: the column keys, plus any retired Field key this template already uses."""

    key = forms.ChoiceField()

    class Meta:
        model = TemplateField
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        keys = api.column_keys()
        current = self.instance.key if self.instance and self.instance.pk else None
        if current and current not in keys:
            keys.append(current)
        self.fields["key"].choices = [(k, k) for k in keys]


class TemplateFieldInline(admin.TabularInline):
    model = TemplateField
    form = TemplateFieldForm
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
