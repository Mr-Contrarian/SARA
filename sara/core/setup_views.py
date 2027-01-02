"""Setup screens owned by core on the shell: severity scales and levels, technicians, company details."""
from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from . import lists
from .models import CompanyDetails, SeverityLevel, SeverityScale, Technician
from .roles import require_perm
from .setup_screens import SEVERITY_LEVELS, SEVERITY_SCALES, TECHNICIANS, register_all

register_all()

PRESET_TEXT = "A preset scale is read-only. Copy it into a new scale, then change the copy."


class ScaleStore(lists.ModelStore):
    """Scales: a preset is never edited or deleted; a new scale may start as a copy of a preset's levels."""

    def add_form(self, data=None):
        form = super().add_form(data)
        if "source_preset" in form.fields:
            form.fields["source_preset"].queryset = SeverityScale.objects.filter(is_preset=True)
            form.fields["source_preset"].required = False
            form.fields["source_preset"].label = "Copy levels from preset"
        return form

    def save(self, form):
        if form.instance.pk and form.instance.is_preset:
            raise ValidationError(PRESET_TEXT)
        creating = form.instance.pk is None
        preset = form.cleaned_data.get("source_preset") if creating else None
        with transaction.atomic():
            obj = super().save(form)
            if preset:
                for level in preset.levels.all():
                    SeverityLevel.objects.create(
                        scale=obj, rank=level.rank, name=level.name, description=level.description,
                        target_response_hours=level.target_response_hours, colour=level.colour)
        return obj

    def delete(self, obj):
        if obj.is_preset:
            raise ValidationError(PRESET_TEXT)
        if obj.contract_id:
            raise ValidationError("This scale belongs to a contract. Change the contract's scale instead.")
        super().delete(obj)


class LevelStore(lists.ModelStore):
    def save(self, form):
        scale = form.instance.scale
        if scale.is_preset:
            raise ValidationError(PRESET_TEXT)
        return super().save(form)

    def delete(self, obj):
        if obj.scale.is_preset:
            raise ValidationError(PRESET_TEXT)
        super().delete(obj)


@require_perm("core.view_severityscale")
def severity_scales(request):
    store = ScaleStore(SEVERITY_SCALES, SeverityScale.objects.select_related("source_preset"))
    return lists.serve(request, SEVERITY_SCALES, store, empty="No severity scales yet.")


@require_perm("core.view_severitylevel")
def severity_levels(request, pk):
    scale = get_object_or_404(SeverityScale, pk=pk)
    store = LevelStore(SEVERITY_LEVELS, scale.levels.all(), {"scale": scale})
    crumbs = [("Severity scales", reverse("severity_scales"))]
    return lists.serve(request, SEVERITY_LEVELS, store, crumbs=crumbs, title=f"{scale.name} levels",
                       empty="No levels yet. A scale has at most 5.")


@require_perm("core.view_technician")
def technicians(request):
    return lists.serve(request, TECHNICIANS, Technician.objects.all(), empty="No technicians yet.")


class CompanyForm(forms.ModelForm):
    clear_logo = forms.BooleanField(required=False, label="Remove the logo")

    class Meta:
        model = CompanyDetails
        fields = ["name", "abn", "address", "phone", "email", "logo", "quote_prefix", "quote_validity_days",
                  "capture_missing_text"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self.cleaned_data.get("clear_logo") and not self.files.get("logo"):
            obj.logo = ""
        if commit:
            obj.save()
        return obj


@require_perm("core.view_companydetails")
def company(request):
    details = CompanyDetails.load()
    can_change = request.user.has_perm("core.change_companydetails")
    if request.method == "POST":
        if not can_change:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        form = CompanyForm(request.POST, request.FILES, instance=details)
        if form.is_valid():
            form.save()
            messages.success(request, "Company details saved.")
            return redirect(request.path)
    else:
        form = CompanyForm(instance=details)
    if not can_change:
        for f in form.fields.values():
            f.disabled = True
    return render(request, "sara/company.html", {"form": form, "can_change": can_change, "details": details})
