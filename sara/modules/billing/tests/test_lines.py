"""Brief 10.3: billing lines written at approval."""
from datetime import date
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import override_settings

from sara.core.models import Asset, Frequency, Round, Site
from sara.modules.billing import api as billing_api
from sara.modules.billing.models import BillingLine
from sara.modules.returns import api as returns_api
from sara.modules.work_order_rules import api as rules_api

from .helpers import GOOD, W
from sara.core.tests.helpers import contract_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def set_rules(w, **changes):
    """Change every rule of the demo contract through the api (billable, billing_mode, fixed_amount)."""
    for r in rules_api.list_rules(contract_for(w.site).pk):
        args = dict(
            contract_id=contract_for(w.site).pk, site_id=r["site_id"], class_group_id=r["class_group_id"],
            frequency_id=r["frequency_id"], valid_from=r["valid_from"], scope_location_ids=r["scope_location_ids"],
            client_wo=r["client_wo"], contractor_wo=r["contractor_wo"], valid_to=r["valid_to"],
            billable=r["billable"], billing_mode=r["billing_mode"], fixed_amount=r["fixed_amount"])
        args.update(changes)
        rules_api.upsert_rule(**args)


def approve(w, actions):
    w.stage(actions)
    w.resolve_all()
    returns_api.approve(w.ret, w.user)


def test_pass_bills_one_line_per_work_order_with_copies(w):
    approve(w, [(w.refs[0], dict(GOOD))])
    (res,) = returns_api.approved_results(w.ret)
    lines = BillingLine.objects.filter(round_id=w.round_id)
    assert lines.count() == len(res["work_orders"]) >= 1
    line = lines.first()
    asset = Asset.objects.get(asset_ref=w.refs[0])
    assert line.kind == "asset" and line.asset_ref == w.refs[0] and line.class_name == asset.asset_class.name
    assert line.qty == 1 and line.total == line.unit_price == line.rate_line.unit_price
    assert line.contract_number == contract_for(w.site).number
    assert line.client_wo and line.frequency_code


def test_not_tested_and_removed_bill_nothing(w):
    approve(w, [(w.refs[0], {"result": "Not tested - no access", "tech_initials": "DT1",
                             "date_serviced": date.today()})])
    assert not BillingLine.objects.exists()


def test_non_billable_rule_writes_nothing(w):
    set_rules(w, billable=False)
    approve(w, [(w.refs[0], dict(GOOD))])
    assert not BillingLine.objects.exists()


def test_fixed_per_round_rule_gets_a_lump_sum_and_no_asset_lines(w):
    set_rules(w, billing_mode="fixed_per_round", fixed_amount=Decimal("250.00"))
    approve(w, [(w.refs[0], dict(GOOD))])
    lines = list(BillingLine.objects.filter(round_id=w.round_id))
    assert lines and all(x.kind == "lump_sum" for x in lines)
    assert all(x.total == x.unit_price == Decimal("250.00") and x.asset_ref == "" and x.result_id is None
               for x in lines)
    assert len({x.work_order_rule_id for x in lines}) == len(lines)


def test_lines_cannot_change_but_exported_at(w):
    approve(w, [(w.refs[0], dict(GOOD))])
    line = BillingLine.objects.first()
    with pytest.raises(Exception, match="cannot be changed"), transaction.atomic():
        BillingLine.objects.filter(pk=line.pk).update(unit_price=Decimal("1.00"))
    assert billing_api.mark_exported(w.round_id) >= 1
    assert billing_api.mark_exported(w.round_id) == 0
    assert BillingLine.objects.filter(exported_at__isnull=True).count() == 0
    line.rate_line.delete()  # SET_NULL goes through the trigger
    assert BillingLine.objects.get(pk=line.pk).rate_line_id is None


@pytest.mark.parametrize("column", ["total", "unit_price", "qty", "frequency_code"])
def test_guard_refuses_every_frozen_column(w, column):
    approve(w, [(w.refs[0], dict(GOOD))])
    line = BillingLine.objects.first()
    value = "x" if column == "frequency_code" else line.total + Decimal("1.00")
    with pytest.raises(Exception, match="cannot be changed"), transaction.atomic():
        BillingLine.objects.filter(pk=line.pk).update(**{column: value})


def test_guard_refuses_moving_the_rate_line_to_another_rate_line(w):
    approve(w, [(w.refs[0], dict(GOOD))])
    line = BillingLine.objects.first()
    other = type(line.rate_line).objects.exclude(pk=line.rate_line_id).first()
    assert other is not None
    with pytest.raises(Exception, match="cannot be changed"), transaction.atomic():
        BillingLine.objects.filter(pk=line.pk).update(rate_line=other)
    assert BillingLine.objects.get(pk=line.pk).rate_line_id == line.rate_line_id


def test_non_billable_fixed_per_round_rule_writes_no_lump_sum_even_with_linked_results(w):
    set_rules(w, billable=False, billing_mode="fixed_per_round", fixed_amount=Decimal("250.00"))
    approve(w, [(w.refs[0], dict(GOOD))])
    assert not BillingLine.objects.exists()


def test_delete_site_lines_leaves_other_sites_alone(w):
    approve(w, [(w.refs[0], dict(GOOD))])
    n = BillingLine.objects.filter(round_id=w.round_id).count()
    template = BillingLine.objects.first()
    other_site = Site.objects.exclude(pk=w.site.pk).first()
    other_round = Round.objects.create(site=other_site, contract=contract_for(other_site), period_label="Other 1")
    keep = BillingLine.objects.create(
        kind="lump_sum", round=other_round, frequency=template.frequency, work_order_rule=template.work_order_rule,
        frequency_code="12M", unit_price=Decimal("5.00"), total=Decimal("5.00"))
    assert billing_api.delete_site_lines(w.site.pk) == n
    assert list(BillingLine.objects.values_list("pk", flat=True)) == [keep.pk]


def test_unique_asset_line(w):
    approve(w, [(w.refs[0], dict(GOOD))])
    line = BillingLine.objects.first()
    with pytest.raises(IntegrityError), transaction.atomic():
        BillingLine.objects.create(
            kind="asset", round=line.round, result=line.result, frequency=line.frequency,
            work_order_rule=line.work_order_rule, frequency_code="x", unit_price=1, total=1)


def test_protected_delete_and_reset(w):
    approve(w, [(w.refs[0], dict(GOOD))])
    line = BillingLine.objects.first()
    with pytest.raises(ProtectedError), transaction.atomic():
        line.result.delete()
    with pytest.raises(ProtectedError), transaction.atomic():
        line.work_order_rule.delete()
    assert billing_api.delete_site_lines(w.site.pk) >= 1
    assert not BillingLine.objects.exists()


@pytest.mark.parametrize("setting,sub,gst,total", [
    ("exclusive", "100.00", "10.00", "110.00"), ("inclusive", "110.00", "10.00", "110.00"),
    ("none", "100.00", "0.00", "100.00")])
def test_round_totals_gst(w, setting, sub, gst, total):
    approve(w, [(w.refs[0], dict(GOOD))])
    line_rule = BillingLine.objects.first().work_order_rule
    BillingLine.objects.filter(round_id=w.round_id).delete()
    contract = contract_for(w.site)
    contract.gst_setting = setting
    contract.save()
    freq = Frequency.objects.first()
    rule = line_rule
    with connection.cursor():
        BillingLine.objects.create(
            kind="lump_sum", round_id=w.round_id, frequency=freq, work_order_rule=rule, frequency_code="x",
            unit_price=Decimal(sub), total=Decimal(sub))
    t = billing_api.round_totals(w.round_id)
    assert (t["subtotal"], t["gst"], t["total"], t["gst_setting"], t["line_count"]) == (
        Decimal(sub), Decimal(gst), Decimal(total), setting, 1)


def test_lines_snapshot_sor_code_subsystem_and_rate_description(w):
    from sara.modules.pricing import api as pricing_api
    for rl in pricing_api.list_rate_lines(contract_for(w.site).pk):
        pricing_api.set_rate_line(
            contract_id=contract_for(w.site).pk, kind=rl["kind"], asset_class_id=rl["asset_class_id"],
            frequency_id=rl["frequency_id"], variant=rl["variant"], unit_price=rl["unit_price"],
            description="Service visit", sor_code="SOR-77")
    approve(w, [(w.refs[0], dict(GOOD))])
    line = BillingLine.objects.filter(round_id=w.round_id).first()
    assert line.sor_code == "SOR-77" and line.rate_description == "Service visit"
    group = Asset.objects.get(asset_ref=w.refs[0]).asset_class.group
    while group.parent_id:
        group = group.parent
    assert line.subsystem_name == group.name  # the subsystem is the top-level group
    row = [x for x in billing_api.lines_for_round(w.round_id) if x["asset_ref"] == w.refs[0]][0]
    assert row["sor_code"] == "SOR-77" and row["frequency_months"] == line.frequency.months
    # later edits to the rate line never touch the stored line, and the guard still holds
    pricing_api.set_rate_line(
        contract_id=contract_for(w.site).pk, kind=line.rate_line.kind, asset_class_id=line.rate_line.asset_class_id,
        frequency_id=line.rate_line.frequency_id, variant=line.rate_line.variant,
        unit_price=line.unit_price, sor_code="CHANGED")
    assert BillingLine.objects.get(pk=line.pk).sor_code == "SOR-77"
    for column in ("sor_code", "subsystem_name", "rate_description"):
        with pytest.raises(Exception, match="cannot be changed"), transaction.atomic():
            BillingLine.objects.filter(pk=line.pk).update(**{column: "x"})
