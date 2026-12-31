"""Stage 4a5-1 section 2: work order numbers per round (grid, copy from the previous round, lock, readers).
Rules are read and changed through work_order_rules.api only (the import contract covers tests)."""
from datetime import date

import pytest
from django.core.exceptions import ValidationError

from sara.core.models import AuditEntry, ClassGroup
from sara.core.tests.helpers import contract_for, freq
from sara.modules.rounds import api
from sara.modules.rounds.models import WorkbookCopy
from sara.modules.rounds.tests.test_round_screens import coord, login, viewer  # noqa: F401  (fixtures)
from sara.modules.rounds.tests.test_rounds import _media, world  # noqa: F401  (fixtures)
from sara.modules.work_order_rules import api as rules

pytestmark = pytest.mark.django_db


def contract_id(world):
    return contract_for(world["site"]).pk


def first_round_numbers(world):
    """Put numbers on the rules and drop the fixture round's rows, so the next round is a first round."""
    rules.delete_round_numbers(world["site"].pk)
    for i, r in enumerate(sorted(rules.list_rules(contract_id(world)), key=lambda r: r["id"])):
        rules.upsert_rule(
            contract_id=contract_id(world), site_id=r["site_id"], class_group_id=r["class_group_id"],
            frequency_id=r["frequency_id"], valid_from=r["valid_from"], client_wo=f"C{i}", contractor_wo=f"K{i}")


def plan(world, label, codes, start, end):
    return api.plan_round(world["site"].pk, contract_id(world), label, codes, start, end)


def test_planning_creates_a_row_per_rule_from_the_rule(world):
    first_round_numbers(world)
    rid = plan(world, "2027 H2", ["6M", "12M"], date(2027, 4, 1), date(2027, 4, 30))
    got = rules.round_numbers(rid)
    assert len(got) == 4
    assert {v["client_wo"] for v in got.values()} == {"C0", "C1", "C2", "C3"}
    assert {v["contractor_wo"] for v in got.values()} == {"K0", "K1", "K2", "K3"}


def test_later_round_copies_the_previous_round_not_the_rule(world):
    first_round_numbers(world)
    r1 = plan(world, "R1", ["6M"], date(2027, 4, 1), date(2027, 4, 30))
    rule_id = next(iter(rules.round_numbers(r1)))
    rules.set_round_numbers(r1, {rule_id: {"client_wo": "NEW-1", "contractor_wo": ""}})
    r2 = plan(world, "R2", ["6M"], date(2027, 5, 1), date(2027, 5, 30))
    assert rules.round_numbers(r2)[rule_id] == {"client_wo": "NEW-1", "contractor_wo": ""}
    assert next(r for r in rules.list_rules(contract_id(world)) if r["id"] == rule_id)["client_wo"].startswith("C")


def test_rule_valid_any_day_in_the_period_is_included_and_others_not(world):
    fire = rules.upsert_rule(
        contract_id=contract_id(world), site_id=world["site"].pk, class_group_id=ClassGroup.objects.get(name="Fire").pk,
        frequency_id=freq("6M").pk, valid_from=date(2027, 3, 20))
    mid = plan(world, "Mid", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    assert fire in rules.round_numbers(mid)  # starts inside the period (brief 7.10)
    early = plan(world, "Early", ["6M"], date(2027, 2, 1), date(2027, 2, 10))
    assert fire not in rules.round_numbers(early)
    start_only = plan(world, "Open", ["6M"], date(2027, 4, 1), None)  # blank end = start
    assert fire in rules.round_numbers(start_only)


def test_a_round_without_rows_falls_back_to_the_rule(world):
    first_round_numbers(world)
    rules.delete_round_numbers(world["site"].pk)
    assert rules.round_numbers(world["rid"]) == {}
    rule = rules.list_rules(contract_id(world))[0]
    assert rules.numbers_for(world["rid"], [rule["id"]])[rule["id"]]["client_wo"] == rule["client_wo"] != ""


def test_set_numbers_audits_each_change_and_keeps_missing_keys(world):
    rid = world["rid"]
    rule_id = next(iter(rules.round_numbers(rid)))
    before = AuditEntry.objects.filter(model="work_order_rules.RoundWorkOrder").count()
    assert rules.set_round_numbers(rid, {rule_id: {"client_wo": "  W1  "}}) == 1
    assert rules.round_numbers(rid)[rule_id]["client_wo"] == "W1"
    assert AuditEntry.objects.filter(model="work_order_rules.RoundWorkOrder").count() == before + 1
    assert rules.set_round_numbers(rid, {rule_id: {"client_wo": "W1"}}) == 0
    with pytest.raises(ValidationError):
        rules.set_round_numbers(rid, {rule_id: {"client_wo": "x" * 101}})
    with pytest.raises(ValidationError, match="no work order numbers for rule"):
        rules.set_round_numbers(rid, {999999: {"client_wo": "A"}})


def test_numbers_locked_after_an_imported_copy(world):
    rid = world["rid"]
    api.allocate(rid, [{"technicians": ["AA"], "by": "all", "values": []}])
    assert not api.numbers_locked(rid)
    WorkbookCopy.objects.filter(round_id=rid).update(status="imported")
    assert api.numbers_locked(rid)


def test_grid_rows_are_ordered_and_scoped(world):
    rows = rules.round_number_rows(world["rid"])
    assert [(r["subsystem"], r["frequency"]) for r in rows] == [
        ("Access Control", "6M"), ("Access Control", "12M"), ("CCTV", "6M"), ("CCTV", "12M")]
    assert all(r["scope"] == "Whole site" for r in rows)


def test_round_screen_grid_edit_and_lock(world, coord, viewer):
    rid = world["rid"]
    rule_id = next(iter(rules.round_numbers(rid)))
    page = coord.get(f"/rounds/{rid}/")
    assert b"Work order numbers" in page.content and b"Edit numbers" in page.content
    assert b"Edit numbers" not in viewer.get(f"/rounds/{rid}/").content
    assert viewer.get(f"/rounds/{rid}/numbers/").status_code in (302, 403)
    r = coord.post(f"/rounds/{rid}/numbers/", {f"client-{rule_id}": "ZZ9", f"contractor-{rule_id}": "YY8"})
    assert r.status_code == 302
    assert rules.round_numbers(rid)[rule_id] == {"client_wo": "ZZ9", "contractor_wo": "YY8"}
    api.allocate(rid, [{"technicians": ["AA"], "by": "all", "values": []}])
    WorkbookCopy.objects.filter(round_id=rid).update(status="imported")
    page = coord.get(f"/rounds/{rid}/")
    assert b"Work order numbers are fixed once a return is approved." in page.content
    assert b"Edit numbers" not in page.content
    r = coord.post(f"/rounds/{rid}/numbers/", {f"client-{rule_id}": "NOPE"})
    assert b"Work order numbers are fixed once a return is approved." in r.content
    assert rules.round_numbers(rid)[rule_id]["client_wo"] == "ZZ9"


def test_deleting_a_site_clears_its_round_numbers(world):
    rules.delete_round_numbers(world["site"].pk)
    assert rules.round_numbers(world["rid"]) == {}


def test_round_screen_import_links_for_coordinator_and_admin_only(world, coord, viewer):  # noqa: F811
    """Brief 2.5, 3.2, 7.5: `Import numbers` and `Import a completed workbook` link to the completed import
    screens, shown to Coordinators and Admins only."""
    from django.urls import reverse

    rid = world["rid"]
    numbers_url, completed_url = reverse("completed_import:numbers", args=[rid]), reverse(
        "completed_import:completed", args=[rid])
    page = coord.get(f"/rounds/{rid}/").content.decode()
    assert "Import numbers" in page and numbers_url in page
    assert "Import a completed workbook" in page and completed_url in page
    assert coord.get(numbers_url).status_code == 200 and coord.get(completed_url).status_code == 200
    admin = login("Admin", "round_admin")[0]
    assert "Import numbers" in admin.get(f"/rounds/{rid}/").content.decode()
    other = viewer.get(f"/rounds/{rid}/").content.decode()
    assert "Import numbers" not in other and "Import a completed workbook" not in other
    assert numbers_url not in other and completed_url not in other
    assert viewer.get(numbers_url).status_code in (302, 403)
