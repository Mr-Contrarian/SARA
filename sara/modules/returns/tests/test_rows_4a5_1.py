"""Stage 4a5-1 test round: what evaluate does with generated and completed returns (site ref, rule scope, changes)."""
from datetime import date

import pytest
from django.core.management import call_command
from django.test import override_settings

from sara.core.locations import scope_node
from sara.core.models import Asset, ClassGroup, Field, Frequency
from sara.modules.returns import api
from sara.modules.returns import evaluate as ev_mod
from sara.modules.returns.models import Return
from sara.modules.work_order_rules import api as rules_api

from .test_api import GOOD, W

pytestmark = pytest.mark.django_db
DAY = date(2027, 3, 10).isoformat()


@pytest.fixture
def demo(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield


@pytest.fixture
def with_refs(demo):
    """DEMO-S1 with a site asset ref field and a ref DS<n> on every asset."""
    Field.objects.create(key="site_ref", label="Site asset ref", type="text", role="site_ref", audience="customer")
    for n, asset in enumerate(Asset.objects.filter(site__code="DEMO-S1").order_by("pk"), start=1):
        asset.values = {**asset.values, "site_ref": f"DS{n}"}
        asset.save()


def evals(ret_id):
    return {e.row.asset.asset_ref: e for e in ev_mod.evaluate(Return.objects.get(pk=ret_id)) if e.row.asset_id}


def row(number, ref="", **cells):
    return {"number": number, "ref": ref, "cells": cells}


def stage_completed(w, rows):
    return api.stage_rows(w.copy_id, rows, b"xlsx", w.user, "contractor.xlsx")


# -- 1 ---------------------------------------------------------------------------------------------
def test_a_row_re_entering_its_own_site_ref_in_another_case_is_not_already_on(with_refs):
    w = W()
    mine, other = w.refs[0], w.refs[1]
    own_ref = Asset.objects.get(asset_ref=mine).values["site_ref"]
    other_ref = Asset.objects.get(asset_ref=other).values["site_ref"]
    ret = w.stage([(mine, {**GOOD, "site_ref": own_ref.lower()}), (other, {**GOOD, "site_ref": own_ref.lower()})])
    found = evals(ret)
    assert found[mine].row.checksum_ok is False  # the change is read (a different text), not skipped
    assert found[mine].findings == [] and found[mine].set_values == {"site_ref": own_ref.lower()}
    # control: the same text on another asset of the site is a clash, so the check is live
    clash = [f.message for f in found[other].findings if f.kind == "bad_value"]
    assert clash == [f"Site asset ref {own_ref.lower()} is already on {mine}."]
    assert other_ref != own_ref


# -- 4 ---------------------------------------------------------------------------------------------
def scope_rules(site, contract, level1, groups_by_name=("Access Control",), codes=("6M", "12M")):
    """Replace the site's rules with one rule per subsystem and frequency, scoped to the location node `level1`."""
    rules_api.delete_site_rules(site.pk)
    node = scope_node(site.pk, level1)
    for name in groups_by_name:
        for code in codes:
            rules_api.upsert_rule(
                contract_id=contract.pk, site_id=site.pk, class_group_id=ClassGroup.objects.get(name=name).pk,
                frequency_id=Frequency.objects.get(code=code).pk, valid_from=date(2026, 1, 1),
                scope_location_ids=[node.pk], client_wo=f"WO-{name}-{code}")


def matched(ret_id, ref):
    ev = evals(ret_id)[ref]
    return ev, [f.kind for f in ev.findings]


@pytest.mark.parametrize("source", ["generated", "completed"])
def test_a_rule_scoped_to_a_location_does_not_match_an_asset_outside_it(demo, source):
    from sara.core.tests.helpers import contract_for

    w = W()
    ref = w.refs[0]
    asset = Asset.objects.get(asset_ref=ref)
    inside = asset.location.level1
    scope_rules(w.site, contract_for(w.site), inside)
    if source == "generated":
        ret = w.stage([(ref, dict(GOOD))])
    else:
        ret = stage_completed(w, [row(2, ref, result="Pass", tech_initials="DT1", date_serviced=DAY)])
    ev, kinds = matched(ret, ref)
    assert ev.work_orders and "no_work_order" not in kinds  # inside the scope: matched

    scope_rules(w.site, contract_for(w.site), f"{inside} elsewhere")
    ev, kinds = matched(ret, ref)
    assert ev.work_orders == [] and "no_work_order" in kinds  # outside: no rule covers it


# -- 5, 6 ------------------------------------------------------------------------------------------
KEYS = ("level1", "level2", "level3", "description", "manufacturer", "model", "serial", "condition")


def completed_cells(ref, **over):
    cells = ev_mod.AssetTexts().of(Asset.objects.get(asset_ref=ref), KEYS)
    cells.update(result="Pass", tech_initials="DT1", date_serviced=DAY)
    cells.update(over)
    return cells


def test_one_changed_value_shows_exactly_that_change(demo):
    w = W()
    ref = w.refs[0]
    asset = Asset.objects.get(asset_ref=ref)
    asset.values = {**asset.values, "serial": "SERIAL-AFTER-ISSUE"}  # the register moved on since the copy was issued
    asset.save()
    old = asset.values["model"]
    assert old
    ret = stage_completed(w, [row(2, ref, **completed_cells(ref, model="NEW-MODEL-9"))])
    ev = evals(ret)[ref]
    assert ev.row.checksum_ok is False
    assert [(c["key"], c["old"], c["new"]) for c in ev.changes] == [("model", old, "NEW-MODEL-9")]
    assert ev.set_values == {"model": "NEW-MODEL-9"} and ev.clear_values == []
    # control: the same row with no change has none
    api.reject(ret, w.user)
    ret = stage_completed(w, [row(2, ref, **completed_cells(ref))])
    ev = evals(ret)[ref]
    assert ev.changes == [] and ev.set_values == {}


def test_a_blank_mapped_cell_keeps_the_assets_value(demo):
    w = W()
    ref = w.refs[0]
    before = dict(Asset.objects.get(asset_ref=ref).values)
    assert before["description"] and before["serial"]
    ret = stage_completed(w, [row(2, ref, **completed_cells(ref, model="NEW-MODEL-9", description="", serial=""))])
    ev = evals(ret)[ref]
    assert ev.clear_values == [] and [c["key"] for c in ev.changes] == ["model"]
    for e in api.review(ret)["exceptions"]:
        api.resolve(e["id"], "accept", w.user)
    api.approve(ret, w.user)
    after = Asset.objects.get(asset_ref=ref).values
    assert after["model"] == "NEW-MODEL-9"
    assert after["description"] == before["description"] and after["serial"] == before["serial"]


# -- 7 ---------------------------------------------------------------------------------------------
def test_a_new_asset_with_no_subsystem_needs_one(demo):
    w = W()
    new = dict(asset_class="Mystery Box", level1="Main", result="Pass", tech_initials="DT1",
               date_serviced=DAY)
    ret = stage_completed(w, [row(2, "", **new)])
    (ev,) = [e for e in ev_mod.evaluate(Return.objects.get(pk=ret)) if e.row.row_number == 2]
    assert [(f.kind, f.message) for f in ev.findings if f.kind == "missing_required"
            and "Subsystem" in f.message] == [("missing_required", "Subsystem is required.")]
    api.reject(ret, w.user)
    ret = stage_completed(w, [row(2, "", subsystem="Access Control", **new)])  # control: a subsystem column
    (ev,) = [e for e in ev_mod.evaluate(Return.objects.get(pk=ret)) if e.row.row_number == 2]
    assert not [f for f in ev.findings if "Subsystem is required" in f.message]
