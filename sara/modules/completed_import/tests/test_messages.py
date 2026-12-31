"""Stage 4a5-1 brief 8: the exact messages of the numbers sheet and the completed workbook, and the numbers lock."""
from datetime import date
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client

from sara.core.tests.helpers import contract_for
from sara.modules.completed_import import importer
from sara.modules.rounds import api as rounds_api
from sara.modules.rounds.tests.test_rounds import _media, world  # noqa: F401  (fixtures)
from sara.modules.work_order_rules import api as rules

pytestmark = pytest.mark.django_db


@pytest.fixture
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT

COLS = {"subsystem": "System", "frequency": "Interval", "client": "Customer WO", "contractor": "Contractor WO"}


def numbers_sheet(*rows):
    headings = ["System", "Interval", "Customer WO", "Contractor WO"]
    return SimpleNamespace(headings=headings, rows=[
        SimpleNamespace(number=i + 2, cells=dict(zip(headings, r))) for i, r in enumerate(rows)])


def test_no_rule_line_is_listed_not_blocking_and_matched_lines_stay(world):  # noqa: F811
    grid = rules.round_number_rows(world["rid"])
    sheet = numbers_sheet(("CCTV", "6 Monthly", "C1", "K1"), ("Fire Detection", "6M", "C2", "K2"))
    changes, lines, problems, notes = importer.read_numbers(sheet, COLS, grid)
    assert notes == ["No rule for Fire Detection 6M."] and problems == []
    assert len(changes) == 1 and [x["matched"] for x in lines] == [True, False]  # "6 Monthly" reads as 6M
    cctv_6m = next(r["rule_id"] for r in grid if (r["subsystem"], r["frequency"]) == ("CCTV", "6M"))
    assert changes[cctv_6m] == {"client_wo": "C1", "contractor_wo": "K1"}


def test_two_numbers_names_the_rule_and_blocks(world):  # noqa: F811
    grid = rules.round_number_rows(world["rid"])
    sheet = numbers_sheet(("cctv", "6 Monthly", "C1", ""), ("CCTV", "6M", "C2", ""))  # the sheet's spelling differs
    _, _, problems, notes = importer.read_numbers(sheet, COLS, grid)
    assert problems == ["Two numbers for CCTV 6M."] and notes == []


def login_coordinator():
    user = get_user_model().objects.create_user("ci_coord")
    user.groups.add(Group.objects.get(name="Coordinator"))
    c = Client()
    c.force_login(user)
    return c


def test_completed_workbook_refusals_need_a_copy_then_one_copy(world):  # noqa: F811
    rid = world["rid"]
    c = login_coordinator()
    resp = c.get(f"/completed-import/round/{rid}/completed/")
    assert resp.status_code == 200 and resp.context["errors"] == ["Plan and allocate the round first."]
    rounds_api.allocate(rid, [{"technicians": ["AA"], "by": "level1", "values": ["Block A"]},
                              {"technicians": ["BB"], "by": "level1", "values": ["Block B"]}])
    resp = c.get(f"/completed-import/round/{rid}/completed/")
    assert resp.context["errors"] == ["A completed workbook needs a round with one copy."]
    assert importer.NO_COPY == "Plan and allocate the round first."
    assert importer.ONE_COPY == "A completed workbook needs a round with one copy."


def test_service_date_and_value_map_messages():
    with pytest.raises(ValidationError) as err:
        importer.parse_service_date("")
    assert err.value.messages == ["Enter the date the round was serviced."]
    with pytest.raises(ValidationError) as err:
        importer.parse_service_date("31/12/2027")
    assert err.value.messages == ["Enter the date the round was serviced."]
    assert importer.MAP_VALUES == "Map every result value first."


def test_unmapped_result_value_refuses_with_map_message(world):  # noqa: F811
    from sara.core.models import Field

    Field.objects.get_or_create(key="site_ref", defaults={
        "label": "Site asset ref", "type": "text", "role": "site_ref", "audience": "customer"})
    headings = ["Ref", "Result", "By"]
    sheet = SimpleNamespace(headings=headings, rows=[
        SimpleNamespace(number=2, cells={"Ref": "X1", "Result": "Maybe", "By": "AB"})])
    kwargs = dict(column_keys={"Result": "result", "By": "tech_initials"}, site_ref_heading="Ref",
                  default_initials="", site_id=world["site"].pk, copy_asset_ids=set())
    with pytest.raises(ValidationError) as err:
        importer.build_rows(sheet, value_map={}, service_date="2027-03-05", **kwargs)
    assert err.value.messages == ["Map every result value first."]
    with pytest.raises(ValidationError) as err:
        importer.build_rows(sheet, value_map={"maybe": "Pass"}, service_date="", **kwargs)
    assert err.value.messages == ["Enter the date the round was serviced."]


def test_no_work_order_row_label():
    from sara.modules.returns.counts import NO_WORK_ORDER

    assert NO_WORK_ORDER == "(no work order)"


def test_set_round_numbers_refuses_once_a_return_is_approved(world):  # noqa: F811
    rid = world["rid"]
    rule_id = next(iter(rules.round_numbers(rid)))
    rounds_api.allocate(rid, [{"technicians": ["AA"], "by": "all", "values": []}])
    copy_id = rounds_api.round_copies(rid)[0]["id"]
    rounds_api.set_copy_status(copy_id, "imported")
    with pytest.raises(ValidationError) as err:
        rules.set_round_numbers(rid, {rule_id: {"client_wo": "NOPE"}})
    assert err.value.messages == ["Work order numbers are fixed once a return is approved."]
    assert rules.round_numbers(rid)[rule_id]["client_wo"] != "NOPE"
