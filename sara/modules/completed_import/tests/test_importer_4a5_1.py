"""Stage 4a5-1 test round: frequency texts, numbers import without a contractor column, and the completed
workbook (unmatched site refs, blank rows, default initials). Cross-module reads go through api only."""
from datetime import date
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings

from sara.core.models import Asset, ClassGroup, Field, Round, Site
from sara.core.tests.helpers import contract_for, freq, make_site
from sara.modules.completed_import import importer
from sara.modules.returns import api as returns_api
from sara.modules.rounds import api as rounds_api
from sara.modules.work_order_rules import api as rules_api

pytestmark = pytest.mark.django_db


def sheet(headings, *rows):
    return SimpleNamespace(
        headings=list(headings),
        rows=[SimpleNamespace(number=i + 2, cells=dict(zip(headings, r))) for i, r in enumerate(rows)])


# -- 11, 12 ----------------------------------------------------------------------------------------
def test_frequency_code_matches_whatever_the_case():
    assert importer.frequency_months("Q", {"q": 3}) == 3
    assert importer.frequency_months("q", {"q": 3}) == 3
    assert importer.frequency_months("Q", {}) is None  # control: no code, and no other reading of a bare Q


def test_the_n_m_form_needs_no_code():
    assert importer.frequency_months("4M", {}) == 4
    assert importer.frequency_months("4m", {}) == 4


# -- 3 ---------------------------------------------------------------------------------------------
def test_numbers_import_with_no_contractor_column_keeps_each_stored_contractor_number():
    site = make_site()
    contract = contract_for(site)
    wanted = {}
    for group, code, client, contractor in (("Fire", "6M", "C-FIRE-6", "K-FIRE-6"), ("CCTV", "12M", "C-CCTV-12", "K-CCTV-12")):
        rule_id = rules_api.upsert_rule(
            contract_id=contract.pk, site_id=site.pk, class_group_id=ClassGroup.objects.get(name=group).pk,
            frequency_id=freq(code).pk, valid_from=date(2026, 1, 1), client_wo=client, contractor_wo=contractor)
        wanted[group] = (rule_id, contractor)
    rnd = Round.objects.create(site=site, contract=contract, period_label="N1", planned_start=date(2027, 3, 1))
    rnd.frequencies.set([freq("6M"), freq("12M")])
    assert rules_api.create_round_numbers(rnd.pk) == 2
    s = sheet(("Subsystem", "Frequency", "Client WO"), ("Fire", "6M", "NEW-FIRE"), ("CCTV", "12 months", "NEW-CCTV"))
    changes, lines, problems, notes = importer.read_numbers(
        s, {"subsystem": "Subsystem", "frequency": "Frequency", "client": "Client WO", "contractor": ""},
        rules_api.round_number_rows(rnd.pk))
    assert problems == [] and notes == [] and all("contractor_wo" not in c for c in changes.values())
    assert rules_api.set_round_numbers(rnd.pk, changes) == 2
    stored = rules_api.round_numbers(rnd.pk)
    for group, (rule_id, contractor) in wanted.items():
        assert stored[rule_id] == {"client_wo": f"NEW-{group.upper()}", "contractor_wo": contractor}


# -- completed workbook ---------------------------------------------------------------------------
@pytest.fixture
def world(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        field, _ = Field.objects.get_or_create(
            key="site_ref", defaults={"label": "Site asset ref", "type": "text", "role": "site_ref",
                                      "audience": "customer"})
        site = Site.objects.get(code="DEMO-S1")
        assets = list(Asset.objects.filter(site=site, status=Asset.Status.ACTIVE).order_by("pk"))
        for n, asset in enumerate(assets, start=1):
            asset.values = {**asset.values, field.key: f"DS{n}"}
            asset.save()
        rid = rounds_api.plan_round(site.pk, contract_for(site).pk, "CI 1", ["6M", "12M"], date(2027, 3, 1),
                                    date(2027, 3, 31))
        (copy_id,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
        yield SimpleNamespace(site=site, copy_id=copy_id, key=field.key, copy_ids=rounds_api.copy_asset_ids(copy_id),
                              user=get_user_model().objects.create_user("ci_coord"), assets=assets)


def build(world, s, column_keys, default_initials=""):
    return importer.build_rows(
        s, column_keys=column_keys, site_ref_heading="Ref", value_map={"y": "Pass"}, service_date="2027-03-10",
        default_initials=default_initials, site_id=world.site.pk, copy_asset_ids=world.copy_ids)


def test_an_unmatched_site_ref_stays_in_the_cells_and_is_on_the_new_asset_after_approval(world):
    cols = {"Done": "result", "By": "tech_initials", "Class": "asset_class", "Subsystem": "subsystem",
            "Level 1": "level1"}
    s = sheet(("Ref", "Done", "By", "Class", "Subsystem", "Level 1"),
              ("NOT-ON-FILE-1", "Y", "DT1", "Demo Card Reader", "Access Control", "Block A"))
    rows, summary = build(world, s, cols)
    assert summary["new"] == 1 and summary["unmatched"] == ["NOT-ON-FILE-1"]
    assert rows[0]["ref"] == "" and rows[0]["cells"][world.key] == "NOT-ON-FILE-1"
    ret = returns_api.stage_rows(world.copy_id, rows, b"xlsx", world.user, "done.xlsx")
    for e in returns_api.review(ret)["exceptions"]:
        if not e["resolution"]:
            returns_api.resolve(e["id"], "accept", world.user)
    assert returns_api.review(ret)["summary"]["exceptions_left"] == 0
    assert returns_api.review(ret)["new_assets"][0]["values"][world.key] == "NOT-ON-FILE-1"
    returns_api.approve(ret, world.user)
    made = Asset.objects.get(site=world.site, **{f"values__{world.key}": "NOT-ON-FILE-1"})
    assert made.pk not in {a.pk for a in world.assets}


# -- 14 --------------------------------------------------------------------------------------------
def test_a_blank_row_counts_as_skipped_not_new(world):
    s = sheet(("Ref", "Done", "By"), ("", "", ""), ("   ", "", " "))
    rows, summary = build(world, s, {"Done": "result", "By": "tech_initials"})
    assert rows == [] and (summary["skipped"], summary["new"], summary["read"]) == (2, 0, 2)
    one = sheet(("Ref", "Done", "By"), ("", "", ""), (world.assets[0].values[world.key], "Y", "AB"))
    rows, summary = build(world, one, {"Done": "result", "By": "tech_initials"})
    assert (summary["skipped"], summary["new"], summary["matched"]) == (1, 0, 1)  # control: a filled row is read


# -- 15 --------------------------------------------------------------------------------------------
def test_blank_initials_take_the_default_initials_and_given_ones_stay(world):
    a, b = [x for x in world.assets if x.pk in world.copy_ids][:2]
    s = sheet(("Ref", "Done", "By"), (a.values[world.key], "Y", ""), (b.values[world.key], "Y", "AB"))
    rows, _ = build(world, s, {"Done": "result", "By": "tech_initials"}, default_initials=" ZZ ")
    assert [r["cells"]["tech_initials"] for r in rows] == ["ZZ", "AB"]
    ret = returns_api.stage_rows(world.copy_id, rows, b"xlsx", world.user, "done.xlsx")
    staged = {r["asset_ref"]: r["tech_initials"] for r in returns_api.review(ret)["results"]}
    assert staged == {a.asset_ref: "ZZ", b.asset_ref: "AB"}
    again = build(world, s, {"Done": "result", "By": "tech_initials"})[0]  # control: with no default it stays blank
    assert again[0]["cells"]["tech_initials"] == ""
