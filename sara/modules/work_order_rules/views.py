"""Work order rules on the shell (stage 4b-2 section 1.7)."""
from django import forms

from sara.core import filterbar, lists
from sara.core.models import Client, Contract, Location, Site
from sara.core.roles import require_perm

from .models import WorkOrderRule
from .screens import RULES, register_all

register_all()


class RuleFormBase(forms.ModelForm):
    """Hands the form's scope links to model.clean(), which runs before they are saved (as the admin form does).
    A one-cell form without the scope leaves the saved links alone."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "scope_locations" in self.fields:
            field = self.fields["scope_locations"]
            field.queryset = Location.objects.filter(level3="", level4="").exclude(level1="").select_related("site")
            field.label_from_instance = lambda n: f"{n.site.code}: {' / '.join(n.path())}"

    def clean(self):
        if "scope_locations" in self.fields:
            self.instance._pending_scope = list(self.cleaned_data.get("scope_locations") or [])
        try:
            return super().clean()
        finally:
            if self.errors:
                self.instance._pending_scope = None


class RuleStore(lists.ModelStore):
    form_base = RuleFormBase


@require_perm("work_order_rules.view_workorderrule")
def rules(request):
    bar = filterbar.Bar(request, [
        filterbar.Select("client", "Client", [(c.pk, c.code) for c in Client.objects.all()]),
        filterbar.Select("contract", "Contract", [(c.pk, c.number) for c in Contract.objects.all()]),
        filterbar.Select("site", "Site", [(s.pk, s.code) for s in Site.objects.all()]),
    ], text=False)
    qs = WorkOrderRule.objects.select_related("contract", "site", "class_group", "frequency").prefetch_related(
        "scope_locations")
    defaults = {}
    if bar.int("client"):
        qs = qs.filter(contract__client_id=bar.int("client"))
    if bar.int("contract"):
        qs = qs.filter(contract_id=bar.int("contract"))
        defaults["contract_id"] = bar.int("contract")
    if bar.int("site"):
        qs = qs.filter(site_id=bar.int("site"))
        defaults["site_id"] = bar.int("site")
    store = RuleStore(RULES, qs, defaults)
    return lists.serve(request, RULES, store, filters_html=bar.html(), empty="No work order rules match.")
