"""Stage 3b-2 section 2.1: one test per protected link of the evidence chain (spec 5, integrity rule 1).

The links are found through `_meta`, so a new PROTECT link to one of the guarded models is covered
automatically; a link with no builder here fails (it is not skipped). Each builder makes a parent with
exactly one dependent through the link under test and nothing else (the shared chain of
tests/evidence.py is deliberately not used). A dependent that cannot exist without another protected
child of the same parent (an asset needs a location on its site) is listed as a companion; the
refusal must name the dependent and nothing beyond the dependent and its companions."""
from datetime import date

import pytest
from django.apps import apps
from django.core.files.base import ContentFile
from django.db.models import PROTECT
from django.db.models.deletion import ProtectedError

from sara.core.models import (
    AssetClass, ClassGroup, Defect, Location, Round, SeverityLevel, SeverityScale,
)
from sara.core.tests.helpers import freq, make_asset, make_contract, make_site, contract_for
from sara.modules.billing.models import BillingLine
from sara.modules.class_library.models import TaskList
from sara.modules.customer_reports.models import CustomerTemplate
from sara.modules.customer_reports.tests.helpers import tiny_workbook
from sara.modules.quotes.models import Quote, QuoteDefect, QuoteLine
from sara.modules.returns.models import Return, ResultWorkOrder, ReturnRow, RoundResult
from sara.modules.rounds.models import CopyAsset, WorkbookCopy
from sara.modules.work_order_rules.models import RoundWorkOrder, WorkOrderRule

pytestmark = pytest.mark.django_db

GUARDED = {
    "Client", "Contract", "Site", "Location", "Asset", "Round", "WorkbookCopy", "Return", "RoundResult",
    "Defect", "WorkOrderRule",
}


def guarded_links():
    links = []
    for model in apps.get_models():
        for field in model._meta.get_fields():
            if (field.is_relation and field.many_to_one and field.remote_field.on_delete is PROTECT
                    and field.related_model.__name__ in GUARDED and field.model is model):
                links.append(f"{model._meta.label}.{field.name}")
    return sorted(links)


def _level(contract):
    scale = SeverityScale.objects.create(name=f"Scale {contract.pk}", contract=contract)
    return SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")


def _round(site, label="P1"):
    return Round.objects.create(site=site, contract=contract_for(site), period_label=label, planned_start=date(2027, 1, 1))


def _return(rnd):
    copy = WorkbookCopy.objects.create(round=rnd, copy_number=1)
    ret = Return.objects.create(copy=copy)
    ret.file.save("r.xlsx", ContentFile(b"x"))
    return copy, ret


def _result(rnd, asset, ret):
    return RoundResult.objects.create(round=rnd, asset=asset, source_return=ret, result=RoundResult.Result.PASS)


def _defect(**kw):
    site = kw.pop("site", None) or make_site()
    level = _level(contract_for(site))
    return Defect.objects.create(description="d", severity=level, **kw)


# Each builder returns (parent, dependent, companions).

def b_client():
    contract = make_contract()
    return contract.client, contract, []


def b_client_site():
    site = make_site()
    return site.client, site, [contract_for(site)]


def b_contract_round():
    site = make_site()
    return contract_for(site), _round(site), []


def b_location_site():
    site = make_site()
    loc = Location.objects.create(site=site, level1="B1")
    return site, loc, []


def b_asset_site():
    site = make_site()
    asset = make_asset(site)
    return site, asset, [asset.location]


def b_asset_location():
    asset = make_asset()
    return asset.location, asset, []


def b_round_site():
    site = make_site()
    return site, _round(site), []


def b_defect_asset():
    asset = make_asset()
    return asset, _defect(asset=asset), []


def b_defect_location():
    site = make_site()
    loc = Location.objects.create(site=site, level1="B1")
    return loc, _defect(location=loc, site=site), []


def b_defect_round():
    site = make_site()
    rnd = _round(site)
    loc = Location.objects.create(site=site, level1="B1")
    return rnd, _defect(location=loc, round=rnd, site=site), [loc]


def b_defect_closed_by_round():
    asset = make_asset()
    rnd = _round(asset.site)
    return rnd, _defect(asset=asset, closed_by_round=rnd), []


def b_tasklist_site():
    site = make_site()
    cls = AssetClass.objects.create(group=ClassGroup.objects.get(name="CCTV"), name=f"TL class {site.pk}")
    return site, TaskList.objects.create(asset_class=cls, frequency=freq("6M"), site=site, tasks=["x"]), []


def b_rule_contract():
    site = make_site()
    rule = WorkOrderRule.objects.create(
        contract=contract_for(site), site=site, class_group=ClassGroup.objects.get(name="CCTV"),
        frequency=freq("6M"), valid_from=date(2026, 1, 1))
    return contract_for(site), rule, [site]


def b_rule_site():
    site = make_site()
    rule = WorkOrderRule.objects.create(
        contract=contract_for(site), site=site, class_group=ClassGroup.objects.get(name="CCTV"),
        frequency=freq("6M"), valid_from=date(2026, 1, 1))
    return site, rule, []


def _round_numbers():
    site = make_site()
    rule = WorkOrderRule.objects.create(
        contract=contract_for(site), site=site, class_group=ClassGroup.objects.get(name="CCTV"),
        frequency=freq("6M"), valid_from=date(2026, 1, 1))
    rnd = _round(site)
    return rnd, rule, RoundWorkOrder.objects.create(round=rnd, rule=rule, client_wo="C1")


def b_roundwo_round():
    rnd, _rule, row = _round_numbers()
    return rnd, row, []


def b_roundwo_rule():
    _rnd, rule, row = _round_numbers()
    return rule, row, []


def b_copy_round():
    site = make_site()
    rnd = _round(site)
    return rnd, WorkbookCopy.objects.create(round=rnd, copy_number=1), []


def b_copyasset_asset():
    asset = make_asset()
    copy = WorkbookCopy.objects.create(round=_round(asset.site), copy_number=1)
    return asset, CopyAsset.objects.create(copy=copy, asset=asset), []


def b_return_copy():
    copy, ret = _return(_round(make_site()))
    return copy, ret, []


def b_result_round():
    asset = make_asset()
    rnd = _round(asset.site)
    copy, ret = _return(rnd)
    return rnd, _result(rnd, asset, ret), [copy]


def b_result_asset():
    asset = make_asset()
    rnd = _round(asset.site)
    _copy, ret = _return(rnd)
    return asset, _result(rnd, asset, ret), []


def b_result_return():
    asset = make_asset()
    rnd = _round(asset.site)
    _copy, ret = _return(rnd)
    return ret, _result(rnd, asset, ret), []


def b_quote_contract():
    contract = make_contract()
    return contract, Quote.objects.create(contract=contract, number="Q1"), []


def b_quoteline_defect():
    asset = make_asset()
    defect = _defect(asset=asset, site=asset.site)
    quote = Quote.objects.create(contract=contract_for(asset.site), number="Q1")
    return defect, QuoteLine.objects.create(quote=quote, kind="remedial", defect=defect, unit_price=1), []


def b_quote_site():
    site = make_site()
    return site, Quote.objects.create(contract=contract_for(site), site=site, number="Q1"), [contract_for(site)]


def b_quotedefect_defect():
    asset = make_asset()
    defect = _defect(asset=asset, site=asset.site)
    quote = Quote.objects.create(contract=contract_for(asset.site), number="Q1")
    return defect, QuoteDefect.objects.create(quote=quote, defect=defect), []


def b_returnrow_asset():
    asset = make_asset()
    _copy, ret = _return(_round(asset.site))
    row = ReturnRow.objects.create(
        return_ref=ret, sheet="CCTV", row_number=3, asset=asset, kind=ReturnRow.Kind.BLANK, checksum_ok=True)
    return asset, row, []


def _work_order():
    asset = make_asset()
    rnd = _round(asset.site)
    _copy, ret = _return(rnd)
    result = _result(rnd, asset, ret)
    rule = WorkOrderRule.objects.create(
        contract=contract_for(asset.site), site=asset.site, class_group=asset.asset_class.group,
        frequency=freq("6M"), valid_from=date(2026, 1, 1))
    return result, rule, ResultWorkOrder.objects.create(result=result, frequency=freq("6M"), rule=rule)


def b_workorder_result():
    result, _rule, wo = _work_order()
    return result, wo, []


def b_workorder_rule():
    _result_, rule, wo = _work_order()
    return rule, wo, []


def _billing_line():
    result, rule, _wo = _work_order()
    line = BillingLine.objects.create(
        kind="asset", round=result.round, result=result, frequency=freq("6M"), work_order_rule=rule,
        frequency_code="6M", unit_price=1, total=1)
    return result, rule, line


def b_billing_round():
    result, _rule, line = _billing_line()
    return result.round, line, [result, WorkbookCopy.objects.get(round=result.round)]


def b_billing_result():
    result, _rule, line = _billing_line()
    return result, line, [ResultWorkOrder.objects.get(result=result)]


def b_billing_rule():
    _result_, rule, line = _billing_line()
    return rule, line, [ResultWorkOrder.objects.get(rule=rule)]


def b_customer_template_client():
    import tempfile

    from django.test import override_settings

    contract = make_contract()
    template = CustomerTemplate(client=contract.client, name="T", kind="asset_register", sheet_name="Data")
    with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
        template.file.save("t.xlsx", ContentFile(tiny_workbook()), save=False)
        template.save()
    return contract.client, template, [contract]


def b_import_run_site():
    from sara.modules.register_import.models import ImportRun

    site = make_site()
    return site, ImportRun.objects.create(site=site, file_name="r.xlsx", sheet_name="S"), []


BUILDERS = {
    "returns.ReturnRow.asset": b_returnrow_asset,
    "returns.ResultWorkOrder.result": b_workorder_result,
    "returns.ResultWorkOrder.rule": b_workorder_rule,
    "core.Contract.client": b_client,
    "core.Site.client": b_client_site,
    "core.Round.contract": b_contract_round,
    "core.Location.site": b_location_site,
    "core.Asset.site": b_asset_site,
    "core.Asset.location": b_asset_location,
    "core.Round.site": b_round_site,
    "core.Defect.closed_by_round": b_defect_closed_by_round,
    "core.Defect.asset": b_defect_asset,
    "core.Defect.location": b_defect_location,
    "core.Defect.round": b_defect_round,
    "class_library.TaskList.site": b_tasklist_site,
    "work_order_rules.WorkOrderRule.contract": b_rule_contract,
    "work_order_rules.WorkOrderRule.site": b_rule_site,
    "work_order_rules.RoundWorkOrder.round": b_roundwo_round,
    "work_order_rules.RoundWorkOrder.rule": b_roundwo_rule,
    "rounds.WorkbookCopy.round": b_copy_round,
    "rounds.CopyAsset.asset": b_copyasset_asset,
    "returns.Return.copy": b_return_copy,
    "returns.RoundResult.round": b_result_round,
    "returns.RoundResult.asset": b_result_asset,
    "returns.RoundResult.source_return": b_result_return,
    "quotes.Quote.contract": b_quote_contract,
    "quotes.QuoteLine.defect": b_quoteline_defect,
    "quotes.Quote.site": b_quote_site,
    "quotes.QuoteDefect.defect": b_quotedefect_defect,
    "customer_reports.CustomerTemplate.client": b_customer_template_client,
    "register_import.ImportRun.site": b_import_run_site,
    "billing.BillingLine.round": b_billing_round,
    "billing.BillingLine.result": b_billing_result,
    "billing.BillingLine.work_order_rule": b_billing_rule,
}


def test_every_guarded_link_has_a_builder():
    links = guarded_links()
    assert links, "no protected links found"
    assert [link for link in links if link not in BUILDERS] == []
    assert [name for name in BUILDERS if name not in links] == []


@pytest.mark.parametrize("link", sorted(BUILDERS), ids=lambda link: link.replace(".", "_"))
def test_deleting_the_parent_is_refused_through_this_link(link):
    parent, dependent, companions = BUILDERS[link]()
    with pytest.raises(ProtectedError) as exc:
        parent.delete()
    named = set(exc.value.protected_objects)
    assert dependent in named
    assert named <= {dependent, *companions}
    type(parent).objects.get(pk=parent.pk)
