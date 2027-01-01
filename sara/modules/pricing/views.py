"""Setup and Contracts screens of Rate Card and Labour Card on the shell."""
from sara.core import filterbar, lists
from sara.core.models import Contract
from sara.core.roles import require_perm

from .models import ContractLabourRate, LabourClass, LabourRole, RateLine, WorkType
from .screens import LABOUR_CLASSES, LABOUR_RATES, LABOUR_ROLES, RATE_LINES, WORK_TYPES, register_all

register_all()


@require_perm("pricing.view_labourclass")
def labour_classes(request):
    return lists.serve(request, LABOUR_CLASSES, LabourClass.objects.all(), empty="No labour classes yet.")


@require_perm("pricing.view_labourrole")
def labour_roles(request):
    return lists.serve(request, LABOUR_ROLES, LabourRole.objects.select_related("labour_class"),
                       empty="No labour roles yet. Add a labour class first.")


@require_perm("pricing.view_worktype")
def work_types(request):
    return lists.serve(request, WORK_TYPES, WorkType.objects.all(), empty="No work types yet.")


def _contract_bar(request):
    return filterbar.Bar(request, [filterbar.Select("contract", "Contract",
                                                    [(c.pk, f"{c.number} {c.name}") for c in Contract.objects.all()])],
                         text=False)


@require_perm("pricing.view_rateline")
def rate_lines(request):
    bar = _contract_bar(request)
    qs = RateLine.objects.select_related("contract", "asset_class", "frequency")
    defaults = {}
    if bar.int("contract"):
        qs = qs.filter(contract_id=bar.int("contract"))
        defaults["contract_id"] = bar.int("contract")
    return lists.serve(request, RATE_LINES, lists.ModelStore(RATE_LINES, qs, defaults), filters_html=bar.html(),
                       empty="No rate lines match.")


@require_perm("pricing.view_contractlabourrate")
def contract_labour_rates(request):
    bar = _contract_bar(request)
    qs = ContractLabourRate.objects.select_related("contract", "role", "role__labour_class", "work_type")
    defaults = {}
    if bar.int("contract"):
        qs = qs.filter(contract_id=bar.int("contract"))
        defaults["contract_id"] = bar.int("contract")
    return lists.serve(request, LABOUR_RATES, lists.ModelStore(LABOUR_RATES, qs, defaults),
                       filters_html=bar.html(), empty="No contract labour rates match.")
