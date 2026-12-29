"""Stage 3b-3 sections 4 and 5: fix once, accept routine, send back (brief 9.2 to 9.5, 9.8)."""
import io
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook

from sara.modules.returns import api
from sara.modules.returns.models import Return, ReturnException

from .test_api import w  # noqa: F401
from .test_screens import GOOD, login, world  # noqa: F401

pytestmark = pytest.mark.django_db
ROUTINE = ("read_only_changed", "new_location", "unknown_initials", "child_elsewhere", "no_result")


def edited(data, per_row):
    """Write `per_row` (a list of {key: value}) into the first rows of the Access Control sheet."""
    wb = load_workbook(io.BytesIO(data))
    ws = wb["Access Control"]
    cols = {c.value: c.column for c in ws[1] if c.value}
    rows = [r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value]
    for r, edits in zip(rows, per_row):
        for k, v in edits.items():
            ws.cell(row=r, column=cols[k]).value = v
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def stage(world, per_row, user):
    return api.stage_return(world["cid"], edited(world["data"], per_row), user, file_name="Tech Upload.xlsx")


def excs(ret, kind=None):
    q = ReturnException.objects.filter(return_ref_id=ret).order_by("pk")
    return list(q.filter(kind=kind) if kind else q)


def test_apply_to_similar_scope(world):
    _, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ"}, {**GOOD, "tech_initials": "ZZ"},
                        {**GOOD, "tech_initials": "YY"}, {**GOOD, "result": "Pass", "manufacturer": "Nobody"}], user)
    zz = [e for e in excs(ret, "unknown_initials") if "'ZZ'" in e.message]
    yy = [e for e in excs(ret, "unknown_initials") if "'YY'" in e.message]
    assert len(zz) == 2 and len(yy) == 1
    assert api.similar_count(zz[0].pk) == 1 and api.similar_count(yy[0].pk) == 0
    # a different kind and a different message are untouched; skip_row is never applied to others
    assert api.resolve(zz[0].pk, "skip_row", user, apply_to_similar=True) == 1
    zz[1].refresh_from_db()
    assert zz[1].resolution == ""
    assert api.resolve(zz[1].pk, "accept", user, apply_to_similar=True) == 1
    assert api.resolve(yy[0].pk, "accept", user, apply_to_similar=True) == 1


def test_apply_to_similar_counts_and_records(world):
    _, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ"}, {**GOOD, "tech_initials": "ZZ"}], user)
    first = excs(ret, "unknown_initials")[0]
    assert api.resolve(first.pk, "accept", user, apply_to_similar=True) == 2
    assert all(e.resolution == "accept" and e.resolved_by == user and e.resolved_at for e in excs(ret, "unknown_initials"))
    # nothing left to cover: already resolved exceptions are never touched again
    assert api.similar_count(first.pk) == 0


def test_pick_applies_only_where_valid(world):
    _, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "manufacturer": "Nobodyy"}, {**GOOD, "manufacturer": "Nobodyy"},
                        {**GOOD, "manufacturer": "Other Co"}], user)
    mans = excs(ret, "unknown_manufacturer")
    assert len(mans) == 3
    pick = api.pick_choices(mans[0].pk)[0]["id"]
    assert api.resolve(mans[0].pk, "pick", user, pick, apply_to_similar=True) == 2
    mans[2].refresh_from_db()
    assert mans[2].resolution == ""


def test_other_return_untouched(world):
    _, user = login("Coordinator")
    ret1 = stage(world, [{**GOOD, "tech_initials": "ZZ"}], user)
    api.reject(ret1, user)
    ret2 = stage(world, [{**GOOD, "tech_initials": "ZZ"}], user)
    a = excs(ret1, "unknown_initials")[0]
    b = excs(ret2, "unknown_initials")[0]
    assert api.similar_count(b.pk) == 0
    with pytest.raises(ValidationError):
        api.resolve(a.pk, "accept", user)  # the first return is rejected
    b.refresh_from_db()
    assert b.resolution == ""


def test_accept_routine_leaves_the_rest(world):
    _, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ"}, {"result": "Pass", "tech_initials": "DT1"},
                        {**GOOD, "result": "Pass", "defect_description": "bent"},
                        {"description": "changed text"}], user)
    before = {e.kind for e in excs(ret)}
    assert {"unknown_initials", "defect_on_pass"} <= before
    counts = api.accept_routine(ret, user)
    assert set(counts) <= set(ROUTINE) and counts["unknown_initials"] == 1 and all(n > 0 for n in counts.values())
    left = excs(ret)
    assert sum(counts.values()) == len([e for e in left if e.kind in ROUTINE and e.resolution == "accept"])
    still = [e for e in left if e.resolution == ""]
    assert still and all(e.kind not in ROUTINE for e in still)
    assert any(e.kind == "defect_on_pass" for e in still)
    with pytest.raises(ValidationError):
        api.approve(ret, user)  # open non-routine exceptions still block approval


def test_screens_fix_once_and_routine(world):
    coord, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ"}, {**GOOD, "tech_initials": "ZZ"}], user)
    page = coord.get(f"/returns/{ret}/").content.decode()
    assert "Also apply to 1 like this" in page and "Accept routine exceptions (2)" in page
    first = excs(ret, "unknown_initials")[0]
    coord.post(f"/returns/exception/{first.pk}/resolve/", {"action": "accept", "apply_to_similar": "1"})
    assert not [e for e in excs(ret) if e.resolution == ""]
    ret2 = stage_again(world, coord, user, ret)
    confirm = coord.get(f"/returns/{ret2}/accept-routine/").content.decode()
    assert "unknown initials" in confirm and "Accept routine exceptions" in confirm
    coord.post(f"/returns/{ret2}/accept-routine/")
    assert not [e for e in excs(ret2) if e.resolution == ""]
    viewer, _ = login("Viewer")
    for url in (f"/returns/{ret2}/accept-routine/", f"/returns/{ret2}/send-back/"):
        assert viewer.post(url).status_code == 403 and viewer.get(url).status_code == 403
    assert viewer.post(f"/returns/exception/{first.pk}/resolve/", {"action": "accept", "apply_to_similar": "1"}
                       ).status_code == 403


def stage_again(world, coord, user, ret):
    api.reject(ret, user)
    return stage(world, [{**GOOD, "tech_initials": "ZZ"}, {**GOOD, "tech_initials": "ZZ"}], user)


# -- send back -----------------------------------------------------------------------------------
def cells(data):
    wb = load_workbook(io.BytesIO(data))
    return {ws.title: {(c.row, c.column): c for row in ws.iter_rows() for c in row}
            for ws in wb.worksheets if ws.title not in ("Tasks", "Help", "Lists", "Meta")}, wb


def sara_comments(data):
    sheets, _ = cells(data)
    return [(s, k, c.comment.text) for s, cs in sheets.items() for k, c in cs.items()
            if c.comment is not None and c.comment.author == "SARA"]


def test_send_back_marks_and_reuploads(world):
    coord, user = login("Coordinator")
    uploaded = edited(world["data"], [{**GOOD, "tech_initials": "ZZ"}, {**GOOD, "tech_initials": "ZZ"}])
    ret = api.stage_return(world["cid"], uploaded, user, file_name="Tech Upload.xlsx")
    n_open = len([e for e in excs(ret) if e.resolution == ""])
    assert n_open == 2
    page = coord.get(f"/returns/{ret}/send-back/").content.decode()
    assert "marked with the 2 open exceptions. Continue?" in page
    assert api.send_back(ret, user) == ret
    row = Return.objects.get(pk=ret)
    assert row.status == "rejected" and row.sent_back_by == user and row.sent_back_at
    assert api.send_back.__doc__
    assert row.copy.status == "issued" and row.copy.version == 1
    with row.sent_back_file.open("rb") as fh:
        marked = fh.read()
    assert api.sent_back_name(row) == "Tech Upload_sent-back.xlsx"
    notes = sara_comments(marked)
    assert len(notes) == 2 and all(t == "initials 'ZZ' are not all technicians." for _, _, t in notes)
    sheets, _ = cells(marked)
    up_sheets, _ = cells(uploaded)
    for s, cs in sheets.items():
        assert {k: c.value for k, c in cs.items()} == {k: c.value for k, c in up_sheets[s].items()}
    for s, k, _ in notes:
        assert sheets[s][k].fill.start_color.rgb.endswith("FFF0C8")
    page = coord.get(f"/returns/{ret}/").content.decode()
    assert "Download the marked workbook" in page
    d = coord.get(f"/returns/{ret}/marked/")
    assert d.status_code == 200 and "Tech Upload_sent-back.xlsx" in d["Content-Disposition"]
    viewer, _ = login("Viewer")
    assert viewer.get(f"/returns/{ret}/marked/").status_code == 200
    # re-upload of the marked file stages exactly the same exceptions
    again = api.stage_return(world["cid"], marked, user, file_name="Tech Upload_sent-back.xlsx")
    key = lambda r: sorted((e.kind, e.row.sheet, e.row.row_number, e.message) for e in excs(r))  # noqa: E731
    assert key(again) == key(ret)


def test_send_back_twice_clears_old_marks(world):
    _, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ"}, {**GOOD, "tech_initials": "ZZ"}], user)
    api.send_back(ret, user)
    with Return.objects.get(pk=ret).sent_back_file.open("rb") as fh:
        first = fh.read()
    again = api.stage_return(world["cid"], first, user, file_name="x.xlsx")
    fixed = excs(again, "unknown_initials")[0]
    api.resolve(fixed.pk, "accept", user)
    api.send_back(again, user)
    with Return.objects.get(pk=again).sent_back_file.open("rb") as fh:
        second = fh.read()
    notes = sara_comments(second)
    assert len(notes) == 1  # one comment per marked cell, none doubled
    sheets, _ = cells(second)
    issued, _ = cells(__import__("sara.modules.rounds.api", fromlist=["x"]).copy_info(world["cid"])["file"])
    s, k, _ = notes[0]
    assert sheets[s][k].fill.start_color.rgb.endswith("FFF0C8")
    for (s2, k2), cell in sheets[s].items():
        if (s2, k2) != (s, k):
            assert cell.fill.start_color.rgb == issued[s][k2].fill.start_color.rgb if k2 in issued[s] else True
    # the cell that was marked the first time but is now resolved has the issued fill again
    other = next(k2 for s2, k2, _ in sara_comments(first) if k2 != k)
    assert sheets[s][other].fill.start_color.rgb == issued[s][other].fill.start_color.rgb
    assert sheets[s][other].comment is None


def test_marked_workbook_resaved_still_stages(world):
    _, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ"}], user)
    api.send_back(ret, user)
    with Return.objects.get(pk=ret).sent_back_file.open("rb") as fh:
        marked = fh.read()
    out = io.BytesIO()
    load_workbook(io.BytesIO(marked)).save(out)
    assert api.stage_return(world["cid"], out.getvalue(), user)


def test_send_back_with_nothing_open_and_skipped_rows(world):
    _, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ"}, GOOD], user)
    exc = excs(ret, "unknown_initials")[0]
    api.resolve(exc.pk, "skip_row", user)
    assert api.open_marked_count(ret) == 0
    api.send_back(ret, user)
    assert sara_comments(Return.objects.get(pk=ret).sent_back_file.read()) == []
    with pytest.raises(ValidationError):
        api.send_back(ret, user)  # rejected now


def test_file_name_fallback(world):
    _, user = login("Coordinator")
    ret = api.stage_return(world["cid"], edited(world["data"], [{**GOOD, "tech_initials": "ZZ"}]), user)
    assert api.sent_back_name(Return.objects.get(pk=ret)) == "DEMO-S1_DEMO-001_T-1_copy1_v1_sent-back.xlsx"


# -- guards added after mutation scoring (brief 9.2, 9.3, 12.1, 12.3, 12.9) ---------------------------
def _skipped_row_return(world, user):
    """Three rows with initials ZZ; the middle row also has a defect on a Pass and is skipped through it,
    so its ZZ exception stays open on a skipped row."""
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ"},
                        {**GOOD, "tech_initials": "ZZ", "defect_description": "bent"},
                        {**GOOD, "tech_initials": "ZZ"}], user)
    zz = excs(ret, "unknown_initials")
    assert len(zz) == 3
    defect = excs(ret, "defect_on_pass")[0]
    assert defect.row_id == zz[1].row_id
    api.resolve(defect.pk, "skip_row", user)
    zz[1].refresh_from_db()
    assert zz[1].resolution == "" and zz[1].row.skipped
    return ret, zz


def test_apply_to_similar_leaves_a_look_alike_on_a_skipped_row(world):
    _, user = login("Coordinator")
    ret, zz = _skipped_row_return(world, user)
    assert api.similar_count(zz[0].pk) == 1  # the skipped row's exception is not counted
    assert api.similar_count(zz[1].pk) == 0  # and a skipped row's own exception covers nothing
    assert api.resolve(zz[0].pk, "accept", user, apply_to_similar=True) == 2
    for e in zz:
        e.refresh_from_db()
    assert [e.resolution for e in zz] == ["accept", "", "accept"]


def test_pick_is_not_applied_where_the_pick_is_not_a_valid_choice(world, monkeypatch):
    _, user = login("Coordinator")
    ret = stage(world, [{**GOOD, "manufacturer": "Nobodyy"}, {**GOOD, "manufacturer": "Nobodyy"}], user)
    first, second = excs(ret, "unknown_manufacturer")
    assert first.message.split(": ", 1)[1] == second.message.split(": ", 1)[1]
    pick = api.pick_choices(first.pk)[0]["id"]
    real = api.pick_choices
    # the look-alike is a row for which this id is not offered (as with unknown_class rows of another subsystem)
    monkeypatch.setattr(api, "pick_choices", lambda pk: real(pk) if pk == first.pk else [])
    assert api.resolve(first.pk, "pick", user, pick, apply_to_similar=True) == 1
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.resolution == "pick" and first.picked_id == pick
    assert second.resolution == "" and second.picked_id is None


def test_routine_kinds_are_exactly_the_five_and_other_kinds_stay_open(world):
    _, user = login("Coordinator")
    assert set(api.ROUTINE_KINDS) == set(ROUTINE) and len(api.ROUTINE_KINDS) == 5
    ret = stage(world, [{**GOOD, "asset_class": "Demo Door Controller"},  # class_changed
                        {**GOOD, "defect_description": "bent"},           # defect_on_pass
                        {**GOOD, "tech_initials": "ZZ"}], user)           # unknown_initials (routine)
    assert {e.kind for e in excs(ret)} >= {"class_changed", "defect_on_pass", "unknown_initials"}
    assert "accept" in ReturnException.objects.filter(return_ref_id=ret, kind="class_changed")[0].actions
    counts = api.accept_routine(ret, user)
    assert counts == {"unknown_initials": 1}
    open_kinds = {e.kind for e in excs(ret) if e.resolution == ""}
    assert {"class_changed", "defect_on_pass"} <= open_kinds
    assert not open_kinds & set(ROUTINE)
    assert api.routine_open(ret) == {}


def test_accept_routine_rechecks_the_return(w):
    """Accepting a new location lets the row be checked against its parent: child_elsewhere appears
    as a new open exception, and the routine count shows it."""
    w.stage([(("blank", 1), {"level1": "Block Z", "level2": "Roof", "level3": "Plant", "asset_class": "Demo Card Reader",
                              "description": "kid", "parent_barcode": "DB00110001", **GOOD})])
    ret = w.ret
    assert {e.kind for e in excs(ret)} == {"new_location"}
    assert api.routine_open(ret) == {"new_location": 1}
    assert api.accept_routine(ret, w.user) == {"new_location": 1}
    kinds = {e.kind: e for e in excs(ret)}
    assert set(kinds) == {"new_location", "child_elsewhere"}
    assert kinds["child_elsewhere"].resolution == ""
    assert api.routine_open(ret) == {"child_elsewhere": 1}
    assert api.accept_routine(ret, w.user) == {"child_elsewhere": 1}  # a second pass takes the new one
    assert api.routine_open(ret) == {}


def test_whole_row_exception_is_marked_on_column_c_and_column_a_is_clean(world):
    _, user = login("Coordinator")
    ret = stage(world, [{"description": "changed text"}], user)
    whole = [e for e in excs(ret) if e.column_key == ""]
    assert [e.kind for e in whole] == ["no_result"]
    row = whole[0].row.row_number
    api.send_back(ret, user)
    with Return.objects.get(pk=ret).sent_back_file.open("rb") as fh:
        marked = fh.read()
    sheets, _ = cells(marked)
    sheet = sheets[whole[0].row.sheet]
    assert sheet[(row, 3)].comment is not None and sheet[(row, 3)].comment.author == "SARA"
    assert "no result was given" in sheet[(row, 3)].comment.text
    assert sheet[(row, 3)].fill.start_color.rgb.endswith("FFF0C8")
    assert sheet[(row, 1)].comment is None
    assert not sheet[(row, 1)].fill.start_color.rgb.endswith("FFF0C8")
    assert all(k[1] != 1 for _, k, _ in sara_comments(marked))


def test_send_back_does_not_mark_an_exception_on_a_skipped_row(world):
    _, user = login("Coordinator")
    ret, zz = _skipped_row_return(world, user)
    assert api.open_marked_count(ret) == 2
    api.send_back(ret, user)
    with Return.objects.get(pk=ret).sent_back_file.open("rb") as fh:
        marked = fh.read()
    rows = sorted(k[0] for _, k, _ in sara_comments(marked))
    assert rows == sorted([zz[0].row.row_number, zz[2].row.row_number])
    assert zz[1].row.row_number not in rows
