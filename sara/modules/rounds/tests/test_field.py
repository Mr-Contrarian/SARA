"""Stage 3b-3 section 2: a sheet for every subsystem the site's rules cover."""
import io
from datetime import date

import pytest
from openpyxl import load_workbook

from sara.core.models import AssetClass, ClassGroup
from sara.core.tests.helpers import freq
from sara.modules.class_library import api as class_api
from sara.modules.rounds import api
from sara.modules.rounds.models import WorkbookCopy
from sara.modules.work_order_rules import api as rules_api
from sara.modules.work_order_rules.api import upsert_rule

from .test_rounds import _media, world  # noqa: F401  (fixtures)

pytestmark = pytest.mark.django_db


def sheets_of(cid):
    api.generate(cid)
    return load_workbook(io.BytesIO(WorkbookCopy.objects.get(pk=cid).file.read()))


@pytest.fixture
def covered(world):
    """Fire has a rule valid in the round, Intercom's rule ended before it; neither has assets."""
    fire = AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="Fire"), name="Smoke")[0]
    ClassGroup.objects.get(name="Intercom")
    class_api.set_task_list(fire.pk, freq("12M").pk, ["Test detector"])
    contract, site = world["contract"], world["site"]
    upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=ClassGroup.objects.get(name="Fire").pk,
                frequency_id=freq("12M").pk, valid_from=date(2027, 1, 1))
    upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=ClassGroup.objects.get(name="Intercom").pk,
                frequency_id=freq("12M").pk, valid_from=date(2026, 1, 1), valid_to=date(2027, 2, 1))
    return world | {"fire": fire}


def test_covered_subsystems_returns_top_level_groups(covered):
    site, fire_id = covered["site"].pk, ClassGroup.objects.get(name="Fire").pk
    ids = rules_api.covered_subsystems(site, [freq("12M").pk], date(2027, 3, 1), contract_id=covered["contract"].pk)
    assert fire_id in ids and ClassGroup.objects.get(name="Intercom").pk not in ids
    assert rules_api.covered_subsystems(site, [freq("6M").pk], date(2027, 3, 1), contract_id=covered["contract"].pk) == {
        ClassGroup.objects.get(name=n).pk for n in ("CCTV", "Access Control")}


def test_covered_subsystem_of_a_nested_group_is_its_root(covered):
    child = ClassGroup.objects.create(name="Heads", parent=ClassGroup.objects.get(name="Fire"))
    upsert_rule(contract_id=covered["contract"].pk, site_id=covered["site"].pk, class_group_id=child.pk,
                frequency_id=freq("6M").pk, valid_from=date(2027, 1, 1))
    ids = rules_api.covered_subsystems(covered["site"].pk, [freq("6M").pk], date(2027, 3, 1), contract_id=covered["contract"].pk)
    assert ClassGroup.objects.get(name="Fire").pk in ids and child.pk not in ids


def test_location_copy_gets_every_covered_subsystem_even_without_assets(covered):
    (cid,) = api.allocate(covered["rid"], [{"technicians": ["AA"], "by": "all"}])
    wb = sheets_of(cid)
    names = [n for n in wb.sheetnames if n not in ("Tasks", "Help", "Lists", "Meta")]
    assert names == sorted(names) == ["Access Control", "CCTV", "Fire"]  # Intercom rule ended: no sheet
    ws = wb["Fire"]
    assert ws.max_row >= 52 and ws.cell(row=3, column=1).value in (None, "")  # header rows + blank rows only
    assert any(dv.formula1 == "SARA_Classes_3" for dv in ws.data_validations.dataValidation)
    tasks = [[c.value for c in r] for r in wb["Tasks"].iter_rows(min_row=2)]
    assert ["Fire", "Smoke", "12M", 1, "Test detector"] in tasks


def test_subsystem_copy_gets_only_its_subsystems(covered):
    cid, other = api.allocate(covered["rid"], [
        {"technicians": ["AA"], "by": "subsystem", "values": ["CCTV"]},
        {"technicians": ["BB"], "by": "subsystem", "values": ["Access Control"]},
    ])
    assert [n for n in sheets_of(cid).sheetnames if n not in ("Tasks", "Help", "Lists", "Meta")] == ["CCTV"]
    assert [n for n in sheets_of(other).sheetnames if n not in ("Tasks", "Help", "Lists", "Meta")] == ["Access Control"]


def test_rule_valid_only_after_the_round_gives_no_sheet(covered):
    upsert_rule(contract_id=covered["contract"].pk, site_id=covered["site"].pk,
                class_group_id=ClassGroup.objects.get(name="Intercom").pk, frequency_id=freq("6M").pk,
                valid_from=date(2027, 6, 1))
    (cid,) = api.allocate(covered["rid"], [{"technicians": ["AA"], "by": "all"}])
    assert "Intercom" not in sheets_of(cid).sheetnames  # one rule ended, one starts after the round
