"""Side-panel forms of the Contracts section (stage 4b-2 section 1)."""
from django import forms
from django.db.models import Q
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html

from .admin import AssetForm
from .models import Asset, Client, Contract, Location, SeverityScale, Site


class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = ("code", "name", "notes")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.extra_html = self._export_html()

    def _export_html(self):
        """Export setup on the client's own page: the setup packages screen with this client chosen. Only for a saved
        client, and only when the packages module is installed (the screen itself checks who may use it)."""
        if not self.instance.pk:
            return ""
        try:
            url = reverse("packages:export_client")
        except NoReverseMatch:
            return ""
        return format_html('<p><a class="btn" href="{}?client={}">Export setup</a> Save this client\'s setup as a '
                           "package file to move to another install.</p>", url, self.instance.code)


class ContractForm(forms.ModelForm):
    class Meta:
        model = Contract
        fields = ("client", "number", "name", "status", "gst_setting", "require_client_ref",
                  "markup_on_hire", "defect_category_list")

    severity_scale = forms.ModelChoiceField(
        SeverityScale.objects.none(), required=False, label="Severity scale",
        help_text="Choose an unused copy of a preset; a scale already on a contract is changed on its own screen.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["require_client_ref"].label = "Require client reference to issue"
        self.fields["defect_category_list"].label = "Defect category list"
        self.fields["markup_on_hire"].label = "Apply the parts markup to equipment hire"
        current = getattr(self.instance, "severity_scale", None) if self.instance.pk else None
        free = Q(contract__isnull=True, is_preset=False)
        self.fields["severity_scale"].queryset = SeverityScale.objects.filter(free | Q(pk=current.pk) if current else free)
        self.fields["severity_scale"].initial = current
        self.extra_html = self._scale_html()

    def _save_m2m(self):  # the scale lives on SeverityScale.contract; attach it once the contract is saved
        super()._save_m2m()
        chosen = self.cleaned_data.get("severity_scale")
        current = getattr(self.instance, "severity_scale", None)
        if chosen and chosen != current:
            if current:
                current.contract = None
                current.save()
            chosen.contract = self.instance
            chosen.save()

    def _scale_html(self):
        scale = getattr(self.instance, "severity_scale", None) if self.instance.pk else None
        if scale is None:
            return format_html('<p>Severity scale: none. <a href="{}">Copy a preset scale</a> on the Severity '
                               "scales screen.</p>", reverse("severity_scales"))
        return format_html('<p>Severity scale: {}. <a href="{}">Edit levels</a></p>', scale.name,
                           reverse("severity_levels", args=[scale.pk]))


class SiteForm(forms.ModelForm):
    class Meta:
        model = Site
        fields = ("client", "code", "name", "address", "access_notes", "level1_name", "level2_name",
                  "level3_name", "level4_name", "ref_prefix", "capture_blank_levels")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for n in range(1, 5):
            self.fields[f"level{n}_name"].label = f"Level {n} name"
        self.fields["ref_prefix"].label = "Site asset ref prefix"
        self.extra_html = format_html("<p>Next site asset ref number: {} (read only).</p>",
                                      self.instance.next_ref_number) if self.instance.pk else ""


class AssetAddForm(AssetForm):
    """The Add asset side panel, on the admin form's per-class value fields (one implementation of spec 5a.3).
    The add chooser above the list fixes site and class, so the panel opens with both and their fields."""

    class Meta:
        model = Asset
        fields = ("site", "location", "asset_class", "parent")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        site_id = self.instance.site_id
        if not site_id and self.is_bound and str(self.data.get("site", "")).isdigit():
            site_id = int(self.data["site"])
        if self.instance.pk:  # an existing asset: class, site and location are fixed here
            for name in ("site", "location", "asset_class"):
                self.fields.pop(name, None)
        else:
            self.fields["location"].queryset = Location.objects.filter(site_id=site_id)
        self.fields["parent"].queryset = Asset.objects.filter(
            site_id=site_id, status=Asset.Status.ACTIVE, asset_class__container=True)

    def _current_class(self):
        if self.instance.asset_class_id:
            return self.instance.asset_class
        return super()._current_class()


class AssetDetailsForm(AssetAddForm):
    """The Details panel of an asset: its parent container and every active field of its class.
    Class, site and location are fixed here (a location changes with Move to...)."""

    class Meta:
        model = Asset
        fields = ("parent",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["parent"].queryset = self.fields["parent"].queryset.exclude(pk=self.instance.pk)
