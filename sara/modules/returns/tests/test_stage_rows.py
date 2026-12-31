"""Stage 4a5-1 section 3.7 and 7.2/7.3: rows from a contractor's completed workbook staged as a return."""
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import override_settings

from sara.core.models import Asset
from sara.modules.returns.tests.test_api import W
from sara.modules.returns import api
from sara.modules.returns.models import Return, ReturnRow

pytestmark = pytest.mark.django_db
DAY = date(2027, 3, 10).isoformat()


@pytest.fixture(autouse=True)
def demo(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield


def row(number, ref="", **cells):
    return {"number": number, "ref": ref, "cells": cells}


def stage(w, rows):
    return api.stage_rows(w.copy_id, rows, b"xlsx", w.user, "contractor.xlsx")


def test_a_completed_return_is_a_staged_return_with_source_and_keys():
    w = W()
    rid = stage(w, [row(2, w.refs[0], result="Pass", tech_initials="DT1", date_serviced=DAY, tech_notes="")])
    ret = Return.objects.get(pk=rid)
    assert ret.source == "completed" and ret.status == "staged" and ret.original_name == "contractor.xlsx"
    assert ret.sheet_keys == ["result", "tech_initials", "date_serviced", "tech_notes"]
    r = ret.rows.get()
    assert r.asset.asset_ref == w.refs[0] and r.kind == ReturnRow.Kind.RESULT and r.checksum_ok is True
    assert r.sheet == "Access Control"  # SARA's sheet title, from the matched asset's class
    assert r.cells["asset_ref"] == w.refs[0] and "tech_notes" not in r.cells
    assert len(api.review(rid)["results"]) == 1


def test_same_refusals_as_stage_return():
    w = W()
    stage(w, [row(2, w.refs[0], result="Pass", tech_initials="DT1", date_serviced=DAY)])
    with pytest.raises(ValidationError, match="already has a return waiting for review"):
        stage(w, [row(2, w.refs[0], result="Pass", tech_initials="DT1", date_serviced=DAY)])


def test_send_back_is_refused_for_a_completed_return():
    w = W()
    rid = stage(w, [row(2, w.refs[0], result="Pass", tech_initials="DT1", date_serviced=DAY)])
    with pytest.raises(ValidationError, match="Send back works only for SARA's own workbooks."):
        api.send_back(rid, w.user)
    assert Return.objects.get(pk=rid).status == "staged"


def test_a_changed_pre_filled_value_is_compared_with_the_register():
    w = W()
    asset = Asset.objects.get(asset_ref=w.refs[0])
    key = next(k for k, v in (asset.values or {}).items() if v)
    same = stage(w, [row(2, w.refs[0], **{key: str(asset.values[key])}, result="Pass", tech_initials="DT1",
                         date_serviced=DAY)])
    assert Return.objects.get(pk=same).rows.get().checksum_ok is True
    Return.objects.filter(pk=same).update(status="rejected")
    other = stage(w, [row(2, w.refs[0], **{key: "ZZ-CHANGED"}, result="Pass", tech_initials="DT1", date_serviced=DAY)])
    assert Return.objects.get(pk=other).rows.get().checksum_ok is False


def test_unknown_asset_and_new_row():
    w = W()
    rid = stage(w, [
        row(2, "NOPE-1", result="Pass", tech_initials="DT1", date_serviced=DAY),
        row(3, "", subsystem="Access Control", asset_class="Door Controller", level1="Main", result="Pass",
            tech_initials="DT1", date_serviced=DAY),
        row(4, "", subsystem="", result="", tech_initials=""),
    ])
    rows = list(Return.objects.get(pk=rid).rows.order_by("row_number"))
    assert [r.row_number for r in rows] == [2, 3]
    assert rows[0].asset is None and rows[0].cells["asset_ref"] == "NOPE-1"
    assert rows[1].kind == ReturnRow.Kind.NEW and rows[1].sheet == "Access Control"
    kinds = {e["kind"] for e in api.review(rid)["exceptions"]}
    assert "unknown_asset" in kinds
