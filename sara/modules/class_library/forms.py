"""Forms of the Class tree screen (the asset class side panel)."""
from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction

from sara.core.models import AssetClass, AssetClassAlias, ClassPairAlias


class AssetClassPanelForm(forms.ModelForm):
    """Every field of a class the row does not carry, plus its aliases (one per line)."""

    aliases = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 5}),
        help_text="Other names this class goes by in imported files, one per line.",
    )

    remove_pair_aliases = forms.ModelMultipleChoiceField(
        queryset=ClassPairAlias.objects.none(), required=False, widget=forms.CheckboxSelectMultiple,
        label="Import aliases (subsystem / class as typed)",
        help_text="Saved from imports for one subsystem text. Tick one to remove it.")

    class Meta:
        model = AssetClass
        fields = ["name", "requires_barcode", "container", "billable", "rate_variant_required"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["aliases"].initial = "\n".join(self.instance.alias_list)
            pairs = self.instance.pair_aliases.all()
            self.fields["remove_pair_aliases"].queryset = pairs
            if not pairs:
                del self.fields["remove_pair_aliases"]
        else:
            del self.fields["remove_pair_aliases"]

    def clean_aliases(self):
        texts = []
        for line in self.cleaned_data["aliases"].splitlines():
            text = line.strip()
            if text and text.lower() not in [t.lower() for t in texts]:
                texts.append(text)
        own = {a.lower() for a in (self.instance.alias_list if self.instance.pk else [])}
        name = (self.cleaned_data.get("name") or self.data.get("name") or "").strip().lower()
        for text in texts:
            if text.lower() in own:
                continue
            if text.lower() == name:
                raise ValidationError(f"'{text}' is the class name; an alias must be a different name.")
            try:
                AssetClassAlias(asset_class=self.instance if self.instance.pk else None, alias=text).clean()
            except ValidationError as exc:
                raise ValidationError(exc.messages) from None
        return texts

    @transaction.atomic
    def save(self, commit=True):
        obj = super().save(commit=commit)
        if commit:
            for pair in self.cleaned_data.get("remove_pair_aliases") or []:
                pair.delete()
            wanted = self.cleaned_data["aliases"]
            keep = {t.lower() for t in wanted}
            for alias in obj.aliases.all():
                if alias.alias.lower() not in keep:
                    alias.delete()
            have = {a.alias.lower() for a in obj.aliases.all()}
            for text in wanted:
                if text.lower() not in have:
                    AssetClassAlias.objects.create(asset_class=obj, alias=text)
        return obj
