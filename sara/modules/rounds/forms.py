"""Forms of the Contracts screens of the rounds module (stage 4b-2 section 1.9)."""
from django import forms

from . import api
from .models import SheetTemplate, TemplateField


class SheetTemplateForm(forms.ModelForm):
    class Meta:
        model = SheetTemplate
        fields = ["contract", "name", "version", "active"]


class TemplateFieldForm(forms.ModelForm):
    """`key` is a select: the column keys, plus any retired Field key this template already uses."""

    key = forms.ChoiceField()

    class Meta:
        model = TemplateField
        fields = ["key", "label", "hidden", "required", "read_only"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "key" in self.fields:
            keys = api.column_keys()
            current = self.instance.key if self.instance and self.instance.pk else None
            if current and current not in keys:
                keys.append(current)
            self.fields["key"].choices = [(k, k) for k in keys]
