"""The end-to-end scenario (spec 13a rule 2): one fictional round, from setup to reports.

Steps run in order and share state through the module-scoped `world` fixture. The database is rebuilt
before and after so the run does not depend on, or disturb, any other test. Steps 4 to 8 are built in
later stages and stay xfail until then; a later stage replaces an xfail with real assertions and
must not change steps 1 to 3 except to add checks."""
import io
import re
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection, transaction
from django.test import override_settings
from openpyxl import load_workbook

from django.contrib.messages import get_messages
from sara.core.models import AuditEntry, Asset, Contract, Defect, Frequency, Location, Round, Site
from sara.modules.billing import api as billing_api
from sara.modules.billing.models import BillingLine
from sara.modules.pricing import api as pricing_api
from sara.modules.returns import api as returns_api
from sara.modules.returns import events as returns_events
from sara.modules.returns.models import Return, ReturnException, ResultWorkOrder, RoundResult
from sara.core.tests.helpers import rebuild_database, contract_for
from sara.modules.class_library import api as class_api
from sara.modules.rounds import api as rounds_api
from sara.modules.rounds.models import ROUND_ENTRY_KEYS, WorkbookCopy
from sara.modules.rounds.workbook import row_checksum
from sara.modules.work_order_rules import api as rules_api
from sara.demo.generator import CAMERA_EXTRA_STEP, TASKS
from tests.e2e.technician import LockedCell, fill

NEW_COLUMNS = ["tech_notes", "defect_material", "defect_labour", "defect_plant"]
MOVED = 2  # index of the asset the technician moves to the typed room
PLANT_ROOM = {"level1": "Block A", "level2": "Ground", "level3": "Plant Room"}  # a room SARA does not have


@pytest.fixture(scope="module")
def world(django_db_setup, django_db_blocker, tmp_path_factory):
    # django_db_setup is required: without it, a run that reaches this fixture first (the file alone, or
    # first on a worker) has no test database yet and rebuild_database() would hit the real one.
    state = {}
    with django_db_blocker.unblock():
        rebuild_database()
        with override_settings(MEDIA_ROOT=tmp_path_factory.mktemp("media")):
            yield state
        rebuild_database()


def _sheet_rows(wb):
    """(sheet, asset ref) for every asset row, sheets in workbook order."""
    out = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible" or ws.title in ("Tasks", "Help"):
            continue
        out += [(ws.title, ws.cell(row=r, column=1).value) for r in range(3, ws.max_row + 1)
                if ws.cell(row=r, column=1).value]
    return out


def _check_untouched_rows_valid(wb, touched_serial_refs):
    bad = []
    for ws in wb.worksheets:
        if ws.title in ("Tasks", "Help", "Lists", "Meta"):
            continue
        keys = {c.value: c.column for c in ws[1] if c.value}
        for r in range(3, ws.max_row + 1):
            ref = ws.cell(row=r, column=1).value
            if not ref:
                continue
            pairs = []
            for key, col in keys.items():
                if col < 3 or key in ROUND_ENTRY_KEYS:
                    continue
                v = ws.cell(row=r, column=col).value
                pairs.append((key, "" if v is None else (v.date().isoformat() if hasattr(v, "date") else str(v))))
            ok = ws.cell(row=r, column=2).value == row_checksum(ref, pairs)
            if ok == (ref in touched_serial_refs):
                bad.append(ref)
    return bad


def test_1_setup(world):
    call_command("sara_demo", "--seed", "1")
    contract = Contract.objects.get(number="DEMO-001")
    assert contract.client.sites.count() == 2
    camera = Asset.objects.filter(asset_class__name="Demo Fixed Camera").first().asset_class
    f12 = Frequency.objects.get(code="12M")
    for site in contract.client.sites.all():
        lists = class_api.list_task_lists([camera.pk], site_id=site.pk)
        assert {t["source"] for t in lists} == {"site"}, f"{site.code}: task lists were not copied to the site"
    assert class_api.get_task_list(camera.pk, f12.pk, site_id=Site.objects.get(code="DEMO-S1").pk)[-1] == CAMERA_EXTRA_STEP
    assert any(r["scope_location_ids"] for r in rules_api.list_rules(contract.pk))
    world["contract"] = contract.pk


def test_2_round(world):
    site = Site.objects.get(code="DEMO-S1")
    rid = rounds_api.plan_round(site.pk, contract_for(site).pk, "E2E 2027", ["6M", "12M"], date(2027, 3, 1), date(2027, 3, 31))
    (cid,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    data = rounds_api.generate(cid)
    wb = load_workbook(io.BytesIO(data))
    meta = {r[0].value: r[1].value for r in wb["Meta"].iter_rows(min_col=1, max_col=2)}
    assert meta["sara_format"] == "3"
    rows = [[c.value for c in r] for r in wb["Tasks"].iter_rows(min_row=2)]
    camera = {(r[2], r[3]): r[4] for r in rows if r[1] == "Demo Fixed Camera"}
    assert [camera[("6M", n)] for n in (1, 2, 3)] == TASKS["6M"]
    assert [camera[("12M", n)] for n in range(1, 6)] == TASKS["12M"] + [CAMERA_EXTRA_STEP]
    assert {r[2] for r in rows} == {"6M", "12M"}
    for ws in wb.worksheets:
        if ws.title in ("Tasks", "Help", "Lists", "Meta"):
            continue
        keys = [c.value for c in ws[1]]
        assert keys[keys.index("date_serviced") + 1:][:4] == NEW_COLUMNS
    # 3b-3: a sheet for every covered subsystem; Intercom is covered at DEMO-S1 by a rule but has no assets there
    assert {"Intruder Detection", "Access Control", "CCTV", "Fire", "Intercom"} <= set(wb.sheetnames)
    intercom = wb["Intercom"]
    assert not [r for r in range(3, intercom.max_row + 1) if intercom.cell(row=r, column=1).value]
    # 3b-3: the location level cells warn and never refuse
    for ws in wb.worksheets:
        if ws.title in ("Tasks", "Help", "Lists", "Meta"):
            continue
        cols = {c.value: c.column_letter for c in ws[1] if c.value}
        styles = {}
        for dv in ws.data_validations.dataValidation:
            for key in ("level1", "level2", "level3", "level4"):
                if key in cols and any(str(rng).startswith(cols[key]) for rng in dv.sqref.ranges):
                    styles[key] = dv.errorStyle
        assert styles and set(styles.values()) == {"warning"}, ws.title
    world.update(round_id=rid, copy_id=cid, original=data)
    _remove_one_12m_rate(world, wb)


def _remove_one_12m_rate(world, wb):
    """Setup change (stage 4 brief 5.1, 13.1): delete the 12M service rate line of the one (class, variant) that exactly one
    Pass or Fail row with work orders at step 4 uses, so exactly one link has no rate (4a5-1f: no review exception; the
    billing step lists it and Price again bills it). It runs here, not in test_1,
    because the rows are only known once the round's workbook exists; the choice is found from the data."""
    sheet, refs = None, []
    for s_, ref in _sheet_rows(wb):
        sheet = sheet or s_
        if s_ == sheet:
            refs.append(ref)
    with_orders = [refs[i] for i in (0, 1, 3, 4)]  # the rows test_3 passes or fails whose room is known (MOVED is not)
    assets = {a.asset_ref: a for a in Asset.objects.filter(asset_ref__in=refs[:8])}
    key = lambda ref: (assets[ref].asset_class_id, assets[ref].rate_variant)  # noqa: E731
    others = [key(refs[MOVED])]  # it gets work orders at step 6, which must not add an exception at step 5
    unique = [r for r in with_orders if [key(x) for x in with_orders].count(key(r)) == 1 and key(r) not in others]
    assert len(unique) == 1, "exactly one row must own its (class, variant)"
    cls, variant = key(unique[0])
    f12 = Frequency.objects.get(code="12M").pk
    contract = world["contract"]
    assert pricing_api.delete_rate_line(contract, "service", cls, f12, variant) == 1
    world["unpriced_ref"] = unique[0]
    world["unpriced_rate"] = (cls, f12, variant)


def test_3_technician(world):
    original = world["original"]
    wb0 = load_workbook(io.BytesIO(original))
    rows = _sheet_rows(wb0)
    assert len(rows) >= 9, "the scenario needs nine demo assets on the first sheets"
    ws0 = wb0[rows[0][0]]
    sheet = rows[0][0]
    refs = [ref for s, ref in rows if s == sheet]
    assert len(refs) >= 8, "the first sheet needs eight demo assets"
    c = refs
    contract = Contract.objects.get(pk=world["contract"])
    severity = contract.severity_scale.levels.first().name
    today = date.today()
    service = {"tech_initials": "DT1", "date_serviced": today}
    actions = [
        {"sheet": sheet, "ref": c[MOVED], "set": {"result": "Pass", **service, **PLANT_ROOM}},  # moved to a typed room
        *[{"sheet": sheet, "ref": ref, "set": {"result": "Pass", **service}} for ref in c[:3] if ref != c[MOVED]],
        {"sheet": sheet, "ref": c[3], "set": {
            "result": "Fail - defect raised", **service, "defect_description": "Bracket cracked",
            "defect_severity": severity, "defect_material": "1 x detector", "defect_labour": "1 hour",
            "defect_plant": "Ladder", "tech_notes": "Needs a longer bracket"}},
        {"sheet": sheet, "ref": c[4], "set": {"result": "Pass", "tech_initials": "AB/CD", "date_serviced": today}},
        {"sheet": sheet, "ref": c[5], "set": {"serial": "CORRECTED-001"}},
        {"sheet": sheet, "ref": c[6], "set": {"result": "Removed", **service}},
        {"sheet": sheet, "ref": c[7], "set": {"result": "Not tested - no access", **service}},
        {"sheet": sheet, "blank": 1, "set": {
            **PLANT_ROOM, "asset_class": ws0.cell(row=3, column=[
                x.column for x in ws0[1] if x.value == "asset_class"][0]).value,
            "description": "Added by the technician", "result": "New asset", **service}},
    ]
    saved = fill(original, actions)

    wb = load_workbook(io.BytesIO(saved))
    ws = wb[sheet]
    cols = {c_.value: c_.column for c_ in ws[1] if c_.value}
    row = {ws.cell(row=r, column=1).value: r for r in range(3, ws.max_row + 1)}
    cell = lambda ref, key: ws.cell(row=row[ref], column=cols[key]).value  # noqa: E731
    assert [cell(ref, "result") for ref in c[:3]] == ["Pass"] * 3
    assert cell(c[3], "defect_material") == "1 x detector" and cell(c[3], "defect_labour") == "1 hour"
    assert cell(c[3], "defect_plant") == "Ladder" and cell(c[3], "tech_notes") == "Needs a longer bracket"
    assert cell(c[4], "tech_initials") == "AB/CD" and cell(c[5], "serial") == "CORRECTED-001"
    assert cell(c[6], "result") == "Removed" and cell(c[7], "result") == "Not tested - no access"
    blank = next(r for r in range(3, ws.max_row + 1) if not ws.cell(row=r, column=1).value
                 and ws.cell(row=r, column=cols["result"]).value == "New asset")
    assert ws.cell(row=blank, column=cols["description"]).value == "Added by the technician"
    reported = set(c[:8])
    assert all(cell(ref, "result") is None for ref in row if ref not in reported)  # everything else unreported
    # the file reopens, untouched rows keep valid checksums (the serial row no longer matches), protection is on
    assert _check_untouched_rows_valid(wb, {c[MOVED], c[5]}) == []  # the moved row and the serial row changed
    assert all(w.protection.sheet for w in wb.worksheets if w.title not in ("Lists", "Meta"))
    assert wb.security.lockStructure
    # the technician cannot write cells the protection locks
    with pytest.raises(LockedCell):
        fill(original, [{"sheet": sheet, "ref": c[0], "set": {"client_asset_id": "Hacked"}}])  # read-only column
    with pytest.raises(LockedCell):
        fill(original, [{"sheet": sheet, "blank": 1, "set": {"subsystem": "Hacked"}}])  # locked column
    world.update(returned=saved, sheet=sheet, refs=c)


def test_4_import(world):
    """Stage 3b-2. Imports the returned workbook and asserts: the return is stored once and a second import of the same file is refused;
    the Pass rows become results with the technician's initials and date; "AB/CD" becomes two technicians on one result;
    the Fail row becomes a result plus a defect with its severity, material, labour and plant, tech notes on the result;
    the corrected serial is proposed as a change, not applied; Removed, Not tested and New asset rows are proposed as such;
    unreported assets get no result and are listed as unreported (spec 9).

    3b-2 (brief section 8 wins): "AB/CD" are not technicians; the exceptions are `unknown_initials` on that row and
    `no_result` on the corrected-serial row, found from the asset refs, and no others. A copy_number changed in Meta
    and an edited Meta row are refused; nothing is written to the register by staging."""
    user = get_user_model().objects.create_user("coordinator")
    world["user"] = user
    original, copy_id = world["original"], world["copy_id"]

    def meta_edit(data, key, value):
        wb = load_workbook(io.BytesIO(data))
        for row in wb["Meta"].iter_rows(min_col=1, max_col=2):
            if row[0].value == key:
                row[1].value = value
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()

    with pytest.raises(ValidationError, match="not the copy you chose"):
        returns_api.stage_return(copy_id, meta_edit(original, "copy_number", "2"), user)
    with pytest.raises(ValidationError, match="Meta sheet has been changed; it cannot be imported"):
        returns_api.stage_return(copy_id, meta_edit(world["returned"], "template_version", "99"), user)
    assert not Return.objects.exists()

    before = list(Asset.objects.order_by("pk").values_list("pk", "asset_ref", "location_id", "values"))
    ret = returns_api.stage_return(copy_id, world["returned"], user, file_name="Tech Upload.xlsx")
    assert list(Asset.objects.order_by("pk").values_list("pk", "asset_ref", "location_id", "values")) == before
    assert not RoundResult.objects.exists() and not Defect.objects.exists()
    info = rounds_api.copy_info(copy_id)
    assert info["status"] == "returned"
    assert Round.objects.get(pk=world["round_id"]).status == "returned"
    refs = world["refs"]
    found = sorted((e.kind, e.row.asset.asset_ref if e.row.asset_id else "new") for e in
                   ReturnException.objects.filter(return_ref_id=ret))
    assert found == sorted([("unknown_initials", refs[4]), ("no_result", refs[5]),
                            ("new_location", refs[MOVED]), ("new_location", "new")])
    # 4a5-1f: the 12M rate removed in test_2 raises no review exception; billing lists it at step 8
    assert world["unpriced_ref"] == refs[1] and world["unpriced_ref"] not in {refs[4], refs[5]}
    locs = [e for e in ReturnException.objects.filter(return_ref_id=ret, kind="new_location")]
    bare = {e.message[len(f"{e.row.sheet} row {e.row.row_number}: "):] for e in locs}
    assert len(bare) == 1, "both rows name the same typed room, so the same message"
    with pytest.raises(ValidationError, match="already has a return waiting for review. Reject it first."):
        returns_api.stage_return(copy_id, world["returned"], user)
    assert Return.objects.count() == 1

    # 3b-3: send back marks the technician's file; the copy is issued again
    returns_api.send_back(ret, user)
    first = Return.objects.get(pk=ret)
    assert first.status == "rejected" and rounds_api.copy_info(copy_id)["status"] == "issued"
    with first.sent_back_file.open("rb") as fh:
        marked = fh.read()
    sent, up = load_workbook(io.BytesIO(marked)), load_workbook(io.BytesIO(world["returned"]))
    sheet = world["sheet"]
    cols = {c.value: c.column for c in sent[sheet][1] if c.value}
    row_of = {sent[sheet].cell(row=r, column=1).value: r for r in range(3, sent[sheet].max_row + 1)}
    for ws in up.worksheets:
        assert [[c.value for c in r] for r in ws.iter_rows()] == [[c.value for c in r] for r in sent[ws.title].iter_rows()]
    marks = {(c.row, c.column): c for ws_ in [sent[sheet]] for r in ws_.iter_rows() for c in r
             if c.comment is not None and c.comment.author == "SARA"}
    initials_cell = sent[sheet].cell(row=row_of[refs[4]], column=cols["tech_initials"])
    room_cells = [sent[sheet].cell(row=row_of[refs[MOVED]], column=cols["level3"]),
                  *[c for (r, k), c in marks.items() if k == cols["level3"] and r != row_of[refs[MOVED]]]]
    assert len(room_cells) == 2
    for cell in (initials_cell, *room_cells):
        assert (cell.row, cell.column) in marks and cell.fill.start_color.rgb.endswith("FFF0C8")
    # the marked file stages again with the same exceptions
    ret = returns_api.stage_return(copy_id, marked, user, file_name="Tech Upload_sent-back.xlsx")
    world["return_id"] = ret
    sig = lambda r: sorted((e.kind, e.row.sheet, e.row.row_number, e.message)  # noqa: E731
                           for e in ReturnException.objects.filter(return_ref_id=r))
    assert sig(ret) == sig(first.pk)
    assert Return.objects.count() == 2


def test_5_review(world):
    """Stage 3b-2. The review screen lists every proposed change from step 4 with accept and reject; a rejected serial change
    leaves the asset as it was; nothing is written to the asset register before approval (spec 9).

    3b-2: review() shows the proposal; approve() is refused until both exceptions are resolved (accept)."""
    refs, user, ret = world["refs"], world["user"], world["return_id"]
    r = returns_api.review(ret)
    assert len(r["new_assets"]) == 1
    (change,) = [c for c in r["changes"] if c["asset_ref"] == refs[5]]
    assert [c["key"] for c in r["changes"] if c["asset_ref"] == refs[MOVED]] == ["level3"]
    assert (change["asset_ref"], change["key"], change["old"], change["new"]) == (
        refs[5], "serial", Asset.objects.get(asset_ref=refs[5]).values["serial"], "CORRECTED-001")
    assert len(r["results"]) == 8
    by_ref = {x["asset_ref"]: x for x in r["results"]}
    assert by_ref[refs[MOVED]]["work_orders"] == []  # the typed room is unresolved, so no work orders yet
    for ref in (r_ for r_ in refs[:5] if r_ != refs[MOVED]):
        assert [w["frequency"] for w in by_ref[ref]["work_orders"]] == ["6M", "12M"]
        assert by_ref[ref]["frequencies"] == ["6M", "12M"]
    assert by_ref[refs[6]]["result"] == "Removed" and by_ref[refs[7]]["result"] == "Not tested - no access"
    assert by_ref[refs[6]]["work_orders"] == [] and by_ref[refs[7]]["work_orders"] == []
    (defect,) = r["defects"]
    assert (defect["asset_ref"], defect["material"], defect["labour"], defect["plant"]) == (
        refs[3], "1 x detector", "1 hour", "Ladder")
    assert [x["asset_ref"] for x in r["removals"]] == [refs[6]]
    copy_ids = rounds_api.copy_asset_ids(world["copy_id"])
    assert {n["asset_ref"] for n in r["not_reported"]} == (
        set(Asset.objects.filter(pk__in=copy_ids).values_list("asset_ref", flat=True)) - {*refs[:5], refs[6], refs[7]})
    assert refs[5] in {n["asset_ref"] for n in r["not_reported"]}  # changed_only: still not reported
    left = len(r["exceptions"])
    assert left == 4 and r["summary"]["exceptions_left"] == left
    with pytest.raises(ValidationError, match=rf"Resolve every exception before approving \({left} left\)\."):
        returns_api.approve(ret, user)
    # 3b-3: fix once, then accept the routine rest
    new_loc = [e for e in r["exceptions"] if e["kind"] == "new_location"]
    assert len(new_loc) == 2 and returns_api.similar_count(new_loc[0]["id"]) == 1
    assert returns_api.resolve(new_loc[0]["id"], "accept", user, apply_to_similar=True) == 2
    counts = returns_api.accept_routine(ret, user)
    assert counts == {"unknown_initials": 1, "no_result": 1}  # no unpriced exception at all (4a5-1f)
    world["approvals"] = []  # stage 4: record the events step 6 sends
    returns_events.return_approved.connect(lambda sender, **kw: world["approvals"].append(("return", kw)),
                                           weak=False, dispatch_uid="e2e-return")
    returns_events.round_approved.connect(lambda sender, **kw: world["approvals"].append(("round", kw)),
                                          weak=False, dispatch_uid="e2e-round")
    for e in returns_api.review(ret)["exceptions"]:  # anything still open is resolved as before
        if not e["resolution"]:
            returns_api.resolve(e["id"], "accept", user)
    assert returns_api.review(ret)["summary"]["exceptions_left"] == 0
    assert {(e["kind"], e["resolution"]) for e in returns_api.review(ret)["exceptions"]} == {
        ("new_location", "accept"), ("unknown_initials", "accept"), ("no_result", "accept")}
    assert returns_api.review(ret)["summary"]["exceptions_left"] == 0
    assert Asset.objects.get(asset_ref=refs[5]).values["serial"] != "CORRECTED-001"  # nothing written yet


def test_6_approve(world):
    """Stage 3b-2. Approving writes the accepted changes to the register with one audit entry each, links results to the
    return, creates the new asset with the next asset ref, and refuses a second approval of the same return (spec 9, data-model 9).

    3b-2: approve() writes the register, results, work orders (2 per Pass or Fail), the open defect; audit entries carry
    the user; the copy is imported and the round approved."""
    refs, user, ret = world["refs"], world["user"], world["return_id"]
    counts = returns_api.approve(ret, user)
    assert counts == {"new_assets": 1, "changed_assets": 2, "results": 8, "work_orders": 10, "defects": 1, "defects_closed": 0,
                      "removed": 1, "not_reported": counts["not_reported"]}
    assert counts["not_reported"] == len(rounds_api.copy_asset_ids(world["copy_id"])) - 1 - 7  # new asset is reported
    assert Asset.objects.get(asset_ref=refs[5]).values["serial"] == "CORRECTED-001"
    assert Asset.objects.get(asset_ref=refs[6]).status == "removed"
    new = Asset.objects.exclude(asset_ref__in=Asset.objects.filter(
        pk__in=rounds_api.copy_asset_ids(world["copy_id"])).exclude(values__description="Added by the technician")
        .values_list("asset_ref", flat=True)).get(values__description="Added by the technician")
    assert re.fullmatch(r"A\d{6}", new.asset_ref)
    assert (new.location.level1, new.location.level2, new.location.level3) == ("Block A", "Ground", "Plant Room")
    assert Location.objects.filter(site__code="DEMO-S1", level1="Block A", level2="Ground", level3="Plant Room").count() == 1
    assert Asset.objects.get(asset_ref=refs[MOVED]).location_id == new.location_id  # the moved asset is there too
    assert new.asset_class.name == "Demo Card Reader"
    assert new.pk in rounds_api.copy_asset_ids(world["copy_id"])
    results = RoundResult.objects.filter(round_id=world["round_id"])
    assert results.count() == 8
    by_ref = {x.asset.asset_ref: x for x in results}
    assert by_ref[new.asset_ref].result == "New asset"
    assert by_ref[refs[4]].tech_initials == "AB/CD" and by_ref[refs[4]].technicians.count() == 0
    for ref in (*refs[:4], refs[6], refs[7]):
        assert [t.initials for t in by_ref[ref].technicians.all()] == ["DT1"] and by_ref[ref].tech_initials == "DT1"
    assert by_ref[refs[3]].tech_notes == "Needs a longer bracket" and by_ref[refs[3]].result == "Fail - defect raised"
    assert ResultWorkOrder.objects.count() == 10
    assert all(r.work_orders.count() == 2 for r in results.filter(result__in=["Pass", "Fail - defect raised"]))
    (defect,) = Defect.objects.all()
    assert (defect.status, defect.material_required, defect.labour_required, defect.plant_required) == (
        "open", "1 x detector", "1 hour", "Ladder")
    assert defect.asset.asset_ref == refs[3] and defect.round_id == world["round_id"]
    for model, pk in ((Asset, new.pk), (Asset, Asset.objects.get(asset_ref=refs[5]).pk),
                      (RoundResult, by_ref[refs[0]].pk)):
        entries = AuditEntry.objects.filter(model=model._meta.label, object_id=str(pk))
        assert entries.exists() and entries.order_by("-pk").first().user_id == user.pk  # the approval's own entry
    assert rounds_api.copy_info(world["copy_id"])["status"] == "imported"
    assert Round.objects.get(pk=world["round_id"]).status == "approved"
    assert Return.objects.get(pk=ret).status == "approved" and Return.objects.get(pk=ret).approved_by_id == user.pk
    flat = returns_api.result_work_orders(world["round_id"])
    assert len(flat) == 10 == ResultWorkOrder.objects.count()
    assert [(f["asset_ref"], f["frequency"]) for f in flat] == sorted(
        ((f["asset_ref"], f["frequency"]) for f in flat), key=lambda t: (t[0], ["6M", "12M"].index(t[1])))
    with pytest.raises(ValidationError, match="already approved"):
        returns_api.approve(ret, user)


def test_7_billing(world):
    """Stage 4. Approving a return writes one billing line per serviced frequency of each Pass or Fail result whose rule is
    billable and per asset, priced from the contract's rate lines by class, frequency and variant and frozen at approval; an
    unpriced link (no rate, 4a5-1f: not a review exception) and a non-billable rule bill nothing; the round's lump sums bill once when the round is approved.

    Expected values are computed from the database rows. The scenario has one copy, so step 6 made the round approved and sent
    `round_approved` once (recorded in step 5); DEMO-S1 has no fixed rule, so there is no lump sum (section 10 covers it)."""
    rid, ret, refs = world["round_id"], world["return_id"], world["refs"]
    contract = world["contract"]
    assert [kind for kind, _ in world["approvals"]] == ["return", "round"]
    assert world["approvals"][0][1]["return_id"] == ret and world["approvals"][1][1]["round_id"] == rid
    links = list(ResultWorkOrder.objects.filter(result__round_id=rid, result__result__in=["Pass", "Fail - defect raised"])
                 .select_related("result__asset__asset_class", "frequency", "rule"))
    expected = {}
    for link in links:
        if not link.rule.billable or link.rule.billing_mode != "per_asset":
            continue
        asset = link.result.asset
        price = pricing_api.find_rate(contract, "service", asset.asset_class_id, link.frequency_id, asset.rate_variant)
        if price is not None:
            expected[(link.result_id, link.frequency_id)] = (link, price)
    lines = list(BillingLine.objects.filter(round_id=rid))
    assert len(lines) == len(expected) == len(links) - 1  # only the unpriced 12M link is missing
    unpriced = Asset.objects.get(asset_ref=world["unpriced_ref"])
    assert not [x for x in lines if x.asset_ref == unpriced.asset_ref and x.frequency_code == "12M"]
    assert [x.frequency_code for x in lines if x.asset_ref == unpriced.asset_ref] == ["6M"]
    for line in lines:
        link, price = expected[(line.result_id, line.frequency_id)]
        asset = link.result.asset
        assert line.kind == "asset" and line.unit_price == price and line.qty == 1 and line.total == price
        assert line.contract_number == Contract.objects.get(pk=contract).number
        assert (line.client_wo, line.contractor_wo) == (link.rule.client_wo, link.rule.contractor_wo)
        assert (line.asset_ref, line.class_name, line.rate_variant) == (
            asset.asset_ref, asset.asset_class.name, asset.rate_variant)
        assert line.frequency_code == link.frequency.code and line.work_order_rule_id == link.rule_id
    # nothing but billed results bill
    assert {x.asset_ref for x in lines} == {refs[0], refs[1], refs[2], refs[3], refs[4]}
    totals = billing_api.round_totals(rid)
    assert totals["subtotal"] == sum(x.total for x in lines) and totals["line_count"] == len(lines)
    assert len(billing_api.lines_for_round(rid)) == len(lines)
    # a rate change after approval changes no line, and the database refuses an UPDATE of a price
    before = list(BillingLine.objects.order_by("pk").values_list("pk", "unit_price", "total"))
    billed = lines[0]
    pricing_api.set_rate_line(
        contract_id=contract, kind="service", asset_class_id=billed.rate_line.asset_class_id,
        frequency_id=billed.frequency_id, variant=billed.rate_variant, unit_price=billed.unit_price + 5)
    assert list(BillingLine.objects.order_by("pk").values_list("pk", "unit_price", "total")) == before
    with pytest.raises(Exception, match="cannot be changed"), transaction.atomic():
        BillingLine.objects.filter(pk=billed.pk).update(unit_price=1)
    assert connection.connection is not None
    returns_events.return_approved.disconnect(dispatch_uid="e2e-return")
    returns_events.round_approved.disconnect(dispatch_uid="e2e-round")


def test_8_reports(world):
    """Stage 4. The Assurance Report counts due, serviced, not tested and not reported per subsystem and groups by technician
    initials; the Defect Report shows the defect with its labour estimate in the internal view only and never the tech notes;
    the Billing Report total equals the round's totals, lists the no-rate link under exceptions, Price again bills it once its rate is back, and downloads as a CSV
    with one row per billing line; the Asset Register shows the moved asset at its typed room with its work orders per
    frequency (spec 10, brief 6 and 7)."""
    from sara.modules.reports import data
    from sara.modules.reports.excel import CSV_COLUMNS, billing_csv

    rid, refs, site = world["round_id"], world["refs"], Site.objects.get(code="DEMO-S1")

    # Assurance: counted here from the results and the copy assets.
    info = rounds_api.round_assets(rid)
    covered = rules_api.asset_work_orders(
        info["site_id"], [(a["asset_id"], a["class_id"], a["location_id"]) for a in info["assets"]],
        info["frequency_ids"], info["on"], contract_id=info["contract_id"])
    due = {pk for pk, found in covered.items() if found}
    results = {r.asset_id: r for r in RoundResult.objects.filter(round_id=rid, asset_id__in=due)}
    served = [r for r in results.values() if r.result in ("Pass", "Fail - defect raised")]
    nta = [r for r in results.values() if r.result == "Not tested - no access"]
    nto = [r for r in results.values() if r.result == "Not tested - other"]
    report = data.assurance(rid)
    rows = report["sections"][0]["rows"]
    assert report["sections"][0]["columns"][3:9] == ["Due", "Serviced", "Not tested - no access", "Not tested - other",
                                                  "Not reported", "Coverage %"]  # the default Assurance layout (4a8)
    assert (sum(r[3] for r in rows), sum(r[4] for r in rows), sum(r[5] for r in rows), sum(r[6] for r in rows),
            sum(r[7] for r in rows)) == (len(due), len(served), len(nta), len(nto), len(due) - len(results))
    ac = next(r for r in rows if r[1] == "Access Control")
    assert ac[8] == (f"{ac[4] / ac[3] * 100:.1f}%" if ac[3] else "-")
    listed = report["sections"][1]["rows"] if len(report["sections"]) > 1 else []
    assert len(listed) == len(due) - len(results)
    grouped = data.assurance(rid, group_by="technician")["sections"][0]["rows"]
    inits = {r[2]: r for r in grouped if r[1] == "Access Control" and r[2] not in ("", "Total")}
    assert {"AB", "CD"} <= set(inits)
    total = next(r for r in grouped if r[1] == "Access Control" and r[2] == "Total")
    assert total[4] == ac[4]  # the two-technician row counts once in the subsystem total

    # Defect report: internal shows the estimate; customer does not; tech notes never.
    internal = data.defects(site.pk)["sections"][0]
    customer = data.defects(site.pk, customer=True)["sections"][0]
    assert any(row[3] == "Bracket cracked" for row in internal["rows"])
    assert "Labour required" in internal["columns"] and "Labour required" not in customer["columns"]
    shown = " ".join(str(v) for sec in (internal, customer) for row in sec["rows"] for v in row)
    assert "1 hour" in " ".join(str(v) for row in internal["rows"] for v in row)
    assert "1 hour" not in " ".join(str(v) for row in customer["rows"] for v in row)
    assert "Needs a longer bracket" not in shown

    # Billing report and CSV.
    bill = data.billing(rid)
    totals = billing_api.round_totals(rid)
    shown_totals = {r[0]: r[1] for r in bill["sections"][-2]["rows"]}
    assert shown_totals == {"Subtotal": totals["subtotal"], "GST (added)" if totals["gst_setting"] == "exclusive" else
                            next(k for k in shown_totals if k.startswith("GST")): totals["gst"], "Total": totals["total"]}
    exceptions = bill["sections"][-1]["rows"]
    assert [(e[0], e[1]) for e in exceptions if e[2].startswith("No rate for ")] == [(world["unpriced_ref"], "12M")]
    # Price again: still no rate adds nothing; with the 12M rate back it adds exactly one line, and a second press none.
    assert billing_api.price_again(rid) == 0
    cls, f12, variant = world["unpriced_rate"]
    pricing_api.set_rate_line(contract_id=world["contract"], kind="service", asset_class_id=cls, frequency_id=f12,
                              variant=variant, unit_price=Decimal("7.00"))
    n = BillingLine.objects.filter(round_id=rid).count()
    assert billing_api.price_again(rid) == 1 and billing_api.price_again(rid) == 0
    assert BillingLine.objects.filter(round_id=rid).count() == n + 1
    assert BillingLine.objects.filter(round_id=rid, asset_ref=world["unpriced_ref"], frequency_code="12M").count() == 1
    assert billing_api.unpriced_links(rid) == []
    body = billing_csv(billing_api.lines_for_round(rid)).decode("utf-8-sig")
    lines = body.splitlines()
    assert lines[0].split(",") == CSV_COLUMNS and len(lines) == BillingLine.objects.filter(round_id=rid).count() + 1
    assert "Needs a longer bracket" not in body

    # Asset register: the moved asset at its typed room, work orders per frequency.
    from tests.layout_helpers import add_source
    add_source(site.client_id, "asset_ref")  # the internal ref is an Admin-only extra on the default layout (4a8 A4)
    reg = data.asset_register(site.pk, admin=True)["sections"][0]
    row = next(r for r in reg["rows"] if r[reg["columns"].index("Asset ref")] == refs[MOVED])
    assert row[0] == "Block A / Ground / Plant Room"
    wo = row[reg["columns"].index("Work orders (all)")]
    assert wo and all(part.startswith("C-") for part in wo.split("; "))  # plain client work order numbers (4a7)
    assert len(wo.split("; ")) == len(rules_api.asset_work_orders(
        site.pk, [(Asset.objects.get(asset_ref=refs[MOVED]).pk,) + tuple(
            Asset.objects.filter(asset_ref=refs[MOVED]).values_list("asset_class_id", "location_id"))[0]],
        list(Frequency.objects.values_list("pk", flat=True)), date.today())[Asset.objects.get(asset_ref=refs[MOVED]).pk])


def test_9_second_contract(world):
    """Stage 4a2. One site serves two contracts of one client: the second contract (DEMO-ELE, Emergency Lighting) has its own
    rule, round, workbook, return, billing and defects, and nothing of the first contract moves.

    Billing by hand: six Emergency Lighting assets, three Demo Exit Signs at 14.00 and three Demo Emergency Luminaires at
    16.00 (6M prices), every one passed or failed once, each billed once per asset: 3 x 14.00 + 3 x 16.00 = 90.00 ex GST."""
    from decimal import Decimal

    from sara.core.models import ClassGroup
    from sara.core.tests.helpers import make_site
    from sara.modules.reports import data
    from sara.modules.reports.excel import workbook_bytes

    site = Site.objects.get(code="DEMO-S1")
    first = Contract.objects.get(number="DEMO-001")
    second = Contract.objects.get(number="DEMO-ELE")
    f6 = Frequency.objects.get(code="6M")
    group = ClassGroup.objects.get(name="Emergency Lighting", parent__isnull=True)
    first_lines = list(BillingLine.objects.order_by("pk").values_list("pk", "unit_price", "total", "contract_number"))

    # 1. A first-contract rule over the same group, frequency and dates is refused, naming the other contract.
    with pytest.raises(ValidationError, match="Demo Electrical Services"):
        rules_api.upsert_rule(
            contract_id=first.pk, site_id=site.pk, class_group_id=group.pk, frequency_id=f6.pk,
            valid_from=date(2026, 6, 1), client_wo="X", contractor_wo="Y")

    # 2. The second contract's round: one sheet, six assets, none of them in the first contract's workbook.
    rid = rounds_api.plan_round(site.pk, second.pk, "2027-H1", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    (cid,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    original = rounds_api.generate(cid)
    rows = _sheet_rows(load_workbook(io.BytesIO(original)))
    assert {sheet for sheet, _ in rows} == {"Emergency Lighting"} and len(rows) == 6
    first_refs = {ref for _, ref in _sheet_rows(load_workbook(io.BytesIO(world["original"])))}
    assert not first_refs & {ref for _, ref in rows}

    # 3. A round for the second contract at another client's site is refused.
    other = make_site()
    with pytest.raises(ValidationError, match="belongs to a different client than the site"):
        rounds_api.plan_round(other.pk, second.pk, "2027-H1", ["6M"], date(2027, 3, 1), date(2027, 3, 31))

    # 4. Five pass, one fails with a Safety defect (rank 2); import, approve, bill.
    today = date.today()
    service = {"tech_initials": "DT1", "date_serviced": today}
    actions = [{"sheet": "Emergency Lighting", "ref": ref, "set": {"result": "Pass", **service}} for _, ref in rows[:5]]
    actions.append({"sheet": "Emergency Lighting", "ref": rows[5][1], "set": {
        "result": "Fail - defect raised", **service, "defect_description": "Lens cracked", "defect_severity": "Safety",
        "defect_labour": "2 hours"}})
    saved = fill(original, actions)
    ret = returns_api.stage_return(cid, saved, world["user"])
    returns_api.approve(ret, world["user"])
    assert Round.objects.get(pk=rid).status == "approved"
    lines = BillingLine.objects.filter(round_id=rid)
    assert lines.count() == 6 and {x.contract_number for x in lines} == {"DEMO-ELE"}
    # DEMO-ELE subtotal by hand (brief 7.3): the rule covers the Emergency Lighting group at 6M, which holds six assets:
    # three Demo Exit Signs at the 6M price 14.00 = 42.00 and three Demo Emergency Luminaires at the 6M price 16.00 = 48.00.
    # Five Pass and one Fail (defect raised); a Fail is billed like a Pass, so all six rows bill, once each (6M only).
    # 42.00 + 48.00 = 90.00 ex GST.
    assert billing_api.round_totals(rid)["subtotal"] == Decimal("90.00")
    assert list(BillingLine.objects.exclude(round_id=rid).order_by("pk").values_list(
        "pk", "unit_price", "total", "contract_number")) == first_lines
    defect = Defect.objects.get(round_id=rid)
    assert (defect.severity.name, defect.severity.rank, defect.labour_required) == ("Safety", 2, "2 hours")

    # 5. One more first-contract defect at rank 3, then the Defect Report across both contracts.
    first_round = Round.objects.get(pk=world["round_id"])
    level3 = first.severity_scale.levels.filter(rank__gte=3).order_by("rank").first()
    Defect.objects.create(asset=Asset.objects.get(asset_ref=world["refs"][0]), round=first_round,
                          description="Label faded", severity=level3)

    def listed(**kw):
        return data.defects(site.pk, **kw)["sections"][0]["rows"]

    everything = listed()
    ranks = [r[0] for r in everything]
    assert ranks == sorted(ranks) and len(everything) == 3 and ranks[:2] == [1, 2]
    assert [r[2] for r in everything if r[0] == 2] == ["Demo Electrical Services"]
    assert [r[2] for r in listed(contract_id=second.pk)] == ["Demo Electrical Services"]
    assert [r[0] for r in listed(max_rank=2)] == [1, 2] and [r[0] for r in listed(max_rank=1)] == [1]
    report = data.defects(site.pk, contract_id=second.pk, max_rank=2)
    exported = load_workbook(io.BytesIO(workbook_bytes(report)))
    cells = [[c.value for c in row] for ws in exported.worksheets for row in ws.iter_rows()]
    assert any("Lens cracked" in str(v) for row in cells for v in row)
    assert "Contract: Demo Electrical Services" in report["sections"][0]["heading"]
    assert "Priority: 1 to 2" in report["sections"][0]["heading"]


# ---------------------------------------------------------------------------------------------------------------
# Step 10 (stage 4a3): the customer's own templates, filled from the approved round and from the Defect Report.

TEMPLATE_FIXTURES = __import__("pathlib").Path(__file__).resolve().parents[1] / "fixtures"
GOLDEN_FILLS = __import__("pathlib").Path(__file__).resolve().parents[1] / "golden"
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _normalised_sheet(blob: bytes, title: str, last_row: int | None = None) -> dict:
    """Every cell's value or formula, rows 1 to the last written; asset refs, dates and defect ids tokenised (10.15)."""
    from sara.modules.rounds.normalise import REF_IN_TEXT_RE

    refs: dict[str, str] = {}
    ws = load_workbook(io.BytesIO(blob))[title]
    cells = {}
    for row in ws.iter_rows(min_row=1, max_row=last_row or ws.max_row):
        for cell in row:
            v = cell.value
            if v is None:
                continue
            if hasattr(v, "isoformat") or (isinstance(v, str) and ISO_DATE.match(v) and not v.startswith("=")):
                v = "<date>"
            elif isinstance(v, str):
                v = REF_IN_TEXT_RE.sub(lambda m: refs.setdefault(m.group(0), f"@{len(refs) + 1}"), v)
            cells[cell.coordinate] = v
    return {"sheet": title, "cells": cells}


def _golden(update_golden, name: str, data: dict) -> None:
    import json

    text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    path = GOLDEN_FILLS / name
    if update_golden:
        path.write_text(text, encoding="utf-8")
    assert path.exists(), "golden file missing: run pytest --update-golden and tell Caleb"
    assert text == path.read_text(encoding="utf-8")


def _parts(blob: bytes) -> tuple[dict[str, bytes], list[str]]:
    """The decompressed bytes of every part, and the zip entry order."""
    import zipfile

    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return {n: z.read(n) for n in z.namelist()}, [i.filename for i in z.infolist()]


def _upload(client_obj, name, kind, fixture, sheet, first_row):
    from django.core.files.base import ContentFile

    from sara.modules.customer_reports.models import CustomerTemplate

    tpl = CustomerTemplate(client=client_obj, name=name, kind=kind, sheet_name=sheet, first_data_row=first_row)
    tpl.file.save(f"{name}.xlsx", ContentFile((TEMPLATE_FIXTURES / fixture).read_bytes()), save=False)
    tpl.save()
    return tpl


def test_10_customer_templates(world, client, update_golden):
    """Stage 4a3. The customer's own handover and defects templates are filled with DEMO data and still look like the
    customer's files (brief 8).

    By hand, handover: the step 4 round has one RoundResult per asset it covers (8 results, the new and the removed asset
    among them), so the sheet gets 8 rows from row 11, sorted by asset ref, and the Asset Data dropdown covers R11:R18.
    Defects: DEMO-S1 holds the first contract's Bracket cracked and Label faded, the second contract's Lens cracked, and
    the two raised here: 5 open defects, so the 3-row table grows by 2 to row 14, rows ordered by severity rank."""
    import zipfile

    from django.contrib.auth.models import Group

    from sara.core.models import SeverityLevel
    from sara.modules.customer_reports import api as cr_api
    from sara.modules.customer_reports.models import TemplateColumn, TemplateFill, TemplateHeaderCell

    site = Site.objects.get(code="DEMO-S1")
    rid, refs = world["round_id"], world["refs"]
    demo_client = site.client
    coordinator = get_user_model().objects.create_user("cr_coordinator")
    coordinator.groups.add(Group.objects.get(name="Coordinator"))
    viewer = get_user_model().objects.create_user("cr_viewer")
    viewer.groups.add(Group.objects.get(name="Viewer"))

    # Conditions on three assets of the round (10.16): the value map and the number type are exercised.
    for ref, condition in zip(refs[:3], ("2", "3", "4")):
        asset = Asset.objects.get(asset_ref=ref)
        asset.values = {**asset.values, "condition": condition}
        asset.save()

    # ---- 1. Handover ----
    tpl = _upload(demo_client, "Demo handover", "round_handover", "customer_handover_template.xlsx", "Asset Data", 11)
    for cell, fixed, source, kind in (("B4", "Demo asset capture", "", "text"), ("B5", "Demo Services", "", "text"),
                                      ("B6", "", "date_serviced", "date")):
        TemplateHeaderCell.objects.create(template=tpl, cell=cell, fixed_text=fixed, source_key=source, output_type=kind)
    mapping = [
        ("A", "asset_ref", "", {}, "text"), ("C", "barcode", "", {}, "text"), ("D", "class", "", {}, "text"),
        ("E", "field:description", "", {}, "text"), ("G", "location_path", "", {}, "text"),
        ("H", "level1", "", {}, "text"), ("I", "level2", "", {}, "text"), ("J", "level3", "", {}, "text"),
        ("K", "field:condition", "", {}, "number"),
        ("M", "manufacturer", "", {}, "text"), ("O", "field:model", "", {}, "text"),
        ("P", "field:serial", "", {}, "text"), ("Q", "field:date_installed", "", {}, "date"),
        ("R", "status", "", {"active": "In service"}, "text"), ("S", "serviced_yes_no", "", {}, "text"),
        ("T", "defect_yes_no", "", {}, "text"), ("U", "technician_names", "", {}, "text"),
        ("V", "", "Demo Services", {}, "text"),
    ]
    for letter, source, fixed, value_map, kind in mapping:
        TemplateColumn.objects.create(template=tpl, letter=letter, source_key=source, fixed_text=fixed,
                                      value_map=value_map, output_type=kind)
    client.force_login(coordinator)
    resp = client.post("/customer-reports/fill/", {"kind": "round_handover", "round": rid, "template": tpl.pk})
    assert resp.status_code == 200 and resp["Content-Type"].endswith("spreadsheetml.sheet")
    filled = resp.content
    count = RoundResult.objects.filter(round_id=rid).count()
    assert count == 8
    sheet = _normalised_sheet(filled, "Asset Data", last_row=10 + count)
    column_a = [sheet["cells"][f"A{r}"] for r in range(11, 11 + count)]
    assert column_a == sorted(column_a) and len(set(column_a)) == count  # one row per result, sorted
    assert sheet["cells"]["B4"] == "Demo asset capture" and sheet["cells"]["B5"] == "Demo Services"
    assert not any(f"B{r}" in sheet["cells"] for r in range(11, 11 + count))  # the original column of the pair stays blank
    assert {sheet["cells"].get(f"K{r}") for r in range(11, 11 + count)} >= {2, 3, 4}
    _golden(update_golden, "customer_handover_fill.json", sheet)

    original = (TEMPLATE_FIXTURES / "customer_handover_template.xlsx").read_bytes()
    (new_parts, new_order), (old_parts, old_order) = _parts(filled), _parts(original)
    assert new_order == old_order
    sheet_part = "xl/worksheets/sheet3.xml"
    for name in old_order:
        if name != sheet_part:
            assert new_parts[name] == old_parts[name], f"{name} changed"
    xml = new_parts[sheet_part].decode("utf-8")
    assert "<xm:sqref>R11:R18</xm:sqref>" in xml and "<xm:f>Lists!$A$1:$A$4</xm:f>" in xml
    assert xml.rstrip().endswith("</extLst></worksheet>")
    assert TemplateFill.objects.filter(template=tpl, user=coordinator).count() == 1

    # ---- 2. Defects ----
    first_round = Round.objects.get(pk=rid)
    scale = first_round.contract.severity_scale
    level = scale.levels.order_by("rank").first()
    for text in ("Door closer loose", "Cover missing"):
        Defect.objects.create(asset=Asset.objects.get(asset_ref=refs[1]), round=first_round, description=text, severity=level)
    from sara.modules.reports import api as reports_api

    ids = reports_api.defect_ids(site.pk)
    assert len(ids) == 5 > 3

    words = {1: "Critical", 2: "Major", 3: "Minor"}
    severity_map = {lv.name: words.get(lv.rank, "Cosmetic") for lv in SeverityLevel.objects.all()}
    dtpl = _upload(demo_client, "Demo defects", "defects", "customer_defects_template.xlsx", "Defects", 10)
    for cell, source in (("B4", "work_orders"), ("B5", "report_date"), ("B6", "contract_number"), ("B7", "site_name")):
        TemplateHeaderCell.objects.create(template=dtpl, cell=cell, source_key=source)
    for letter, source, value_map in (("B", "barcode", {}), ("C", "description", {}), ("D", "manufacturer", {}),
                                      ("E", "field:model", {}), ("F", "location_path", {}),
                                      ("G", "severity_label", severity_map), ("H", "labour_required", {})):
        TemplateColumn.objects.create(template=dtpl, letter=letter, source_key=source, value_map=value_map)
    resp = client.post("/customer-reports/fill/", {"kind": "defects", "site": site.pk, "template": dtpl.pk})
    assert resp.status_code == 200
    out = resp.content
    sheet = _normalised_sheet(out, "Defects", last_row=14)
    assert sheet["cells"]["B6"] == "Various" and sheet["cells"]["B7"] == site.name  # spans two contracts
    assert sheet["cells"]["B4"] == "C-DEMO-S1-ACC-6M; C-DEMO-S1-ACC-12M; ELE-6M"  # 4a7: plain numbers, joined by the cell
    assert all(sheet["cells"].get(f"C{r}") for r in range(10, 15)) and "C15" not in sheet["cells"]
    assert {sheet["cells"][f"G{r}"] for r in range(10, 15)} <= {"Critical", "Major", "Minor", "Cosmetic"}
    ranks = [Defect.objects.get(pk=pk).severity.rank for pk in ids]
    assert ranks == sorted(ranks)  # the Defect Report's order is kept
    assert all(str(sheet["cells"][f"N{r}"]).startswith("=") for r in range(10, 15))  # formula columns copied to every row
    _golden(update_golden, "customer_defects_fill.json", sheet)

    old = _parts((TEMPLATE_FIXTURES / "customer_defects_template.xlsx").read_bytes())
    new = _parts(out)
    assert new[1] == old[1]
    changed = {n for n in old[1] if new[0][n] != old[0][n]}
    assert changed == {"xl/worksheets/sheet2.xml", "xl/tables/table1.xml"}, changed
    table = new[0]["xl/tables/table1.xml"].decode("utf-8")
    assert 'ref="A9:P14"' in table and "DefectTable[[#This Row],[Labour Hours]]" in table
    xml = new[0]["xl/worksheets/sheet2.xml"].decode("utf-8")
    assert 'sqref="G10:G14"' in xml  # the severity validation covers the new rows

    # ---- 3. Permissions ----
    billing_tpl = _upload(demo_client, "Demo billing", "billing", "customer_defects_template.xlsx", "Defects", 10)
    client.force_login(viewer)
    assert client.post("/customer-reports/fill/", {"kind": "billing", "round": rid, "template": billing_tpl.pk}).status_code == 403
    assert client.get("/customer-reports/fill/").status_code == 403
    client.force_login(coordinator)
    assert client.post("/customer-reports/fill/", {"kind": "billing", "round": rid, "template": billing_tpl.pk}).status_code == 200

    # The demo reset removes the templates and their files.
    assert zipfile.is_zipfile(io.BytesIO(filled))
    from sara.modules.customer_reports.models import CustomerTemplate
    layouts_made = CustomerTemplate.objects.filter(client=demo_client, layout_report__gt="").count()
    assert cr_api.delete_client_templates(demo_client.pk) == 3 + layouts_made  # the report layouts go too (4a8)


REGISTER_FIXTURE = TEMPLATE_FIXTURES / "register_import.xlsx"
REGISTER_ASSIGN = {
    "Building": "level1", "Floor": "level2", "Area/Wing": "level3", "Room": "level4", "SubSystem": "subsystem",
    "AssetType": "class", "Description": "field:description", "Manufacturer": "field:manufacturer",
    "Model": "field:model", "Barcode": "field:barcode", "Serial No.": "field:serial",
    "Condition Rating": "field:condition", "Sub-System ID": "client_group_code",
    "Asset Class ID": "client_class_code", "Full Location": "ignore", "Defects": "ignore",
    "Login Details": "ignore", "Asset Ref": "field:client_asset_id", "Size": "rate_variant",
}


def _import_upload(client, site, path=REGISTER_FIXTURE):
    from django.core.files.uploadedfile import SimpleUploadedFile

    resp = client.post("/register-import/new/", {"site": site.pk, "file": SimpleUploadedFile(path.name, path.read_bytes())})
    assert resp.status_code == 302, resp.content[:300]
    return int(resp["Location"].strip("/").split("/")[-2])


def _register_variant(tmp_path, name, keep_rows, renames=None):
    """The register fixture with only the sheet rows `keep_rows` (a predicate on the row number) and some cell texts
    replaced (`renames`: old text -> new text). The sheet XML is edited in place so the saved formula values stay."""
    import re
    import zipfile

    out = tmp_path / name
    with zipfile.ZipFile(REGISTER_FIXTURE) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            blob = src.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                xml = blob.decode("utf-8")
                xml = re.sub(r'<row r="(\d+)"[^>]*?(?:/>|>.*?</row>)',
                             lambda m: m.group(0) if keep_rows(int(m.group(1))) else "", xml, flags=re.S)
                for old, new in (renames or {}).items():  # the fixture's text cells are inline strings
                    assert xml.count(f"<t>{old}</t>") == 1, old
                    xml = xml.replace(f"<t>{old}</t>", f"<t>{new}</t>")
                blob = xml.encode("utf-8")
            dst.writestr(info, blob)
    return out


def test_11_register_import(world, client, update_golden, tmp_path):
    """Stage 4a4. A new site gets its register from a customer's spreadsheet, and the imported assets run the same
    round, return and billing as the demo's own.

    By hand, from the fixture (tests/fixtures/build_register_import.py): 37 rows in the table, 2 of them blank
    (skipped, not errors), so 35 rows are read. One row (the Asset Ref that equals another row's barcode) is refused,
    so 34 become assets. Four rows share barcode RACK-01; two of the classes are barcode-required, so the first
    required row (REF-G2) keeps it, the other required row takes its Asset Ref (REF-G3), the two rows of the
    other classes go blank, and the required row without a barcode takes REF-N1: 4 barcodes change."""
    from decimal import Decimal

    from django.contrib.auth.models import Group

    from sara.core.models import AssetClass, AssetClassAlias, ClientClassCode, ClassGroup, Manufacturer
    from sara.modules.register_import import importer
    from sara.modules.register_import.models import ImportMapping, ImportRun

    contract = Contract.objects.get(pk=world["contract"])
    demo_client = contract.client
    admin = get_user_model().objects.create_user("ri_admin")
    admin.groups.add(Group.objects.get(name="Admin"))
    coordinator = get_user_model().objects.get(username="cr_coordinator")
    f6 = Frequency.objects.get(code="6M")

    # ---- 1. The site, its rule and rates ----
    s3 = Site.objects.create(client=demo_client, code="DEMO-S3", name="Demo Harbour Works", address="3 Example Street",
                             level1_name="Building", level2_name="Floor", level3_name="Area", level4_name="Room")
    class_api.copy_presets_to_site(s3.pk)
    for sub in ("Intruder Detection", "Access Control", "CCTV"):
        group = ClassGroup.objects.get(name=sub, parent__isnull=True)
        rules_api.upsert_rule(contract_id=contract.pk, site_id=s3.pk, class_group_id=group.pk, frequency_id=f6.pk,
                              valid_from=date(2026, 1, 1), client_wo=f"C-S3-{sub[:3].upper()}",
                              contractor_wo=f"K-S3-{sub[:3].upper()}")
    prices = {}
    for name, variant, price in (("Demo PIR Detector", "", "18.50"), ("Demo Card Reader", "", "22.00"),
                                 ("Demo Fixed Camera", "", "26.00"), ("Demo Door Controller", "Small", "48.00"),
                                 ("Demo Door Controller", "Large", "60.00")):
        cls = AssetClass.objects.get(name=name)
        code = "SOR-" + "".join(ch for ch in name.removeprefix("Demo ") if ch.isalpha())[:4].upper() + variant[:1]
        pricing_api.set_rate_line(contract_id=contract.pk, kind="service", asset_class_id=cls.pk, frequency_id=f6.pk,
                                  variant=variant, unit_price=Decimal(price), sor_code=code, description=f"{name} service")
        prices[(cls.pk, variant)] = (Decimal(price), code)
        assert pricing_api.find_rate_line(contract.pk, "service", cls.pk, f6.pk, variant)["sor_code"] == code
    for name in ("Demo Card Reader", "Demo Fixed Camera"):  # the two barcode-required classes (brief 12.7)
        cc = ClientClassCode.objects.get(client=demo_client, asset_class__name=name)
        cc.barcode_required = True
        cc.save()

    # ---- 2. Import, one view request per screen ----
    client.force_login(admin)
    run_id = _import_upload(client, s3)
    run = ImportRun.objects.get(pk=run_id)
    assert (run.status, run.site_id, run.sheet_name) == ("staged", s3.pk, "Site Register")
    page = client.get(f"/register-import/{run_id}/map/", {"heading_row": 3})
    assert page.status_code == 200 and b"Condition Rating" in page.content
    from sara.modules.register_import.reader import read

    headings = read(REGISTER_FIXTURE.read_bytes(), "Site Register", 3).headings
    post = {"action": "save", "heading_row": 3, "name": "Harbour register", "gap_text": "-", "n": len(headings),
            "repeated_barcodes": "substitute", "substitute_column": "Asset Ref"}
    for i, h in enumerate(headings):
        post[f"heading-{i}"], post[f"target-{i}"] = h, REGISTER_ASSIGN[h]
    resp = client.post(f"/register-import/{run_id}/map/", post)
    assert resp.status_code == 302 and resp["Location"].endswith(f"/{run_id}/resolve/")
    run.refresh_from_db()
    assert run.mapping.name == "Harbour register" and run.mapping.repeated_barcodes == "substitute"
    sheet, plan = importer.plan_for(run)
    assert plan.rows_read == 35 and plan.blank_skipped == 2
    assert {e["name"] for e in plan.new_manufacturers} == {"Zentrix Security"}
    pending = {p["key"]: p for p in plan.pending_classes}
    assert set(pending) == {"cctv|fixed cammera", "cctv|demo thermal camera"}, set(pending)
    assert [(p["field_key"], p["value"]) for p in plan.pending_items] == [("condition", "6")]
    camera = AssetClass.objects.get(name="Demo Fixed Camera")
    cctv = ClassGroup.objects.get(name="CCTV", parent__isnull=True)
    resp = client.post(f"/register-import/{run_id}/resolve/", {
        "n_classes": 2, "n_items": 1, "n_makes": 0,
        "c0_key": "cctv|fixed cammera", "c0_action": "use", "c0_class": camera.pk, "c0_text": "Fixed Cammera",
        "c1_key": "cctv|demo thermal camera", "c1_action": "create", "c1_name": "Demo Thermal Camera",
        "c1_group": cctv.pk, "c1_text": "Demo Thermal Camera",
        "i0_key": "condition|6", "i0_action": "use", "i0_value": "5", "i0_text": "6", "next": "1"})
    assert resp.status_code == 302 and resp["Location"].endswith(f"/{run_id}/preview/")
    run.refresh_from_db()
    sheet, plan = importer.plan_for(run)
    assert not plan.unresolved
    assert [(e["kind"], e["code"]) for e in plan.new_codes] == [("class", "AC-THER")]  # exactly one new code (9.1)
    refused = [r for r in plan.rows if r.errors]
    assert len(refused) == 1 and "BCA-017" in refused[0].errors[0].message  # the Asset Ref that equals a barcode
    assert plan.barcode_changes and len(plan.barcode_changes) == 4, plan.barcode_changes
    page = client.get(f"/register-import/{run_id}/preview/")
    assert page.status_code == 200 and b"Barcodes changed: 4" in page.content
    assert b"New manufacturer (added on import)" in page.content and b"Zentrix Security" in page.content
    # the error is refused to import until skip is ticked
    resp = client.post(f"/register-import/{run_id}/preview/", {"action": "import"})
    assert resp.status_code == 200 and ImportRun.objects.get(pk=run_id).status == "staged"
    resp = client.post(f"/register-import/{run_id}/preview/", {"action": "import", "skip_errors": "1"})
    assert resp.status_code == 302
    run.refresh_from_db()
    assert run.status == "imported" and run.counts["assets"] == 34 and run.counts["skipped"] == 1
    world["s3_run"] = run.pk
    assert (run.counts["classes"], run.counts["manufacturers"], run.counts["codes"], run.counts["locations"]) == (1, 1, 1, 24)
    assert Asset.objects.filter(site=s3).count() == 34
    assert Manufacturer.objects.filter(name="Zentrix Security").exists()
    assert AssetClass.objects.filter(name="Demo Thermal Camera", group=cctv).exists()
    from sara.core.models import ClassPairAlias
    assert ClassPairAlias.objects.filter(asset_class=camera, class_text__iexact="Fixed Cammera").exists()  # pair alias saved (4a11)
    assert ClientClassCode.objects.filter(client=demo_client, code="AC-THER").exists()
    mapping = run.mapping
    assert mapping.aliases.filter(target="5").exists()  # the condition answer is kept per mapping
    skipped = load_workbook(io.BytesIO(importer.skipped_rows_xlsx(run)))
    ws = skipped.worksheets[0]
    last = [c.value for c in ws[1]][-1]
    assert last == "Why skipped" and ws.max_row == 2 and "BCA-017" in str(ws.cell(row=2, column=ws.max_column).value)
    assert len(run.barcode_changes) == 4 and {c["new"] for c in run.barcode_changes} >= {"REF-G3", "REF-N1"}
    page = client.get(f"/register-import/{run_id}/")
    assert page.status_code == 200 and b"Undo import" in page.content

    # ---- 3. The same file for a second new site: saved mapping and aliases, nothing left to import ----
    s4 = Site.objects.create(client=demo_client, code="DEMO-S4", name="Demo Quay Works", address="4 Example Street",
                             level1_name="Building", level2_name="Floor", level3_name="Area", level4_name="Room")
    # The file without its six section-12 rows (the last six rows of the sheet: 35 to 40), so no row is importable.
    no_s12 = _register_variant(tmp_path, "register_s4.xlsx", lambda r: r < 35)
    run4_id = _import_upload(client, s4, no_s12)
    page = client.get(f"/register-import/{run4_id}/map/")
    assert page.status_code == 200 and b"Harbour register" in page.content and b"Condition Rating" in page.content
    post4 = {**post, "heading_row": 3}
    post4["name"] = "Harbour register"  # Save with the page as it stands: the saved mapping's own assignments
    assert {r["heading"]: r["target"] for r in [*page.context["rows"], *page.context["ignored_rows"]]} == {h: REGISTER_ASSIGN[h] for h in headings}
    resp = client.post(f"/register-import/{run4_id}/map/", post4)
    assert resp.status_code == 302 and resp["Location"].endswith(f"/{run4_id}/resolve/")
    assert ImportMapping.objects.filter(client=demo_client).count() == 1  # the same mapping, not a copy
    run4 = ImportRun.objects.get(pk=run4_id)
    sheet4, plan4 = importer.plan_for(run4)
    assert not plan4.unresolved and not plan4.pending_classes and not plan4.pending_items  # the aliases answer them
    # 37 table rows less the six section-12 rows and the blank row before them: 30 rows, 1 blank, 29 read
    assert plan4.rows_read == 29 and not plan4.new_classes and not plan4.new_manufacturers
    assert plan4.rows and all(r.errors for r in plan4.rows)  # every row is a row error
    assert all("is already used by A" in r.errors[0].message for r in plan4.rows)  # every barcode is taken at DEMO-S3
    # without skip, Import is refused; with skip ticked there is nothing left, so the preview says so and Import is off
    url4 = f"/register-import/{run4_id}/preview/"
    resp = client.post(url4, {"action": "import"})
    assert resp.status_code == 200 and ImportRun.objects.get(pk=run4_id).status == "staged"
    resp = client.post(url4, {"action": "recheck", "skip_errors": "1"})
    assert resp.status_code == 200 and b"Nothing to import." in resp.content
    assert not resp.context["plan"].can_import and re.search(rb'<button[^>]*value="import"[^>]*disabled', resp.content)
    resp = client.post(url4, {"action": "import", "skip_errors": "1"})
    assert resp.status_code == 200 and b"Nothing to import." in resp.content
    assert ImportRun.objects.get(pk=run4_id).status == "staged" and not Asset.objects.filter(site=s4).exists()
    with pytest.raises(ValidationError, match="Nothing to import."):
        importer.run_import(ImportRun.objects.get(pk=run4_id), admin)

    # ---- undo is allowed while nothing is in a round: DEMO-S5 gets three Block A rows with new barcodes ----
    s5 = Site.objects.create(client=demo_client, code="DEMO-S5", name="Demo Pier Works", address="5 Example Street",
                             level1_name="Building", level2_name="Floor", level3_name="Area", level4_name="Room")
    only_three = _register_variant(tmp_path, "register_s5.xlsx", lambda r: r <= 6,
                                   {"BCA-001": "S5-001", "BCA-002": "S5-002", "BCA-003": "S5-003"})
    run5_id = _import_upload(client, s5, only_three)
    resp = client.post(f"/register-import/{run5_id}/map/", {**post, "heading_row": 3})
    assert resp.status_code == 302 and resp["Location"].endswith(f"/{run5_id}/resolve/")
    run5 = ImportRun.objects.get(pk=run5_id)
    sheet5, plan5 = importer.plan_for(run5)
    assert plan5.rows_read == 3 and not plan5.unresolved and not any(r.errors for r in plan5.rows)
    resp = client.post(f"/register-import/{run5_id}/preview/", {"action": "import"})
    assert resp.status_code == 302
    run5.refresh_from_db()
    assert run5.status == "imported" and run5.counts["assets"] == 3 and Asset.objects.filter(site=s5).count() == 3
    assert {a.value("barcode") for a in Asset.objects.filter(site=s5)} == {"S5-001", "S5-002", "S5-003"}
    assert importer.can_undo(run5)
    assert b"Undo import" in client.get(f"/register-import/{run5_id}/").content
    resp = client.post(f"/register-import/{run5_id}/undo/")
    assert resp.status_code == 302
    run5.refresh_from_db()
    assert run5.status == "undone" and not Asset.objects.filter(site=s5).exists()
    assert not Location.objects.filter(site=s5).exists()
    assert Asset.objects.filter(site=s3).count() == 34  # the DEMO-S3 register is untouched

    # ---- 4. A round for DEMO-S3: generate, return all Pass, approve, bill with SOR codes, fill two templates ----
    from collections import Counter

    from sara.modules.customer_reports.models import TemplateColumn, TemplateHeaderCell

    rid = rounds_api.plan_round(s3.pk, contract.pk, "S3 2027", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    copies = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    cid = copies[0]
    run.refresh_from_db()
    assert not importer.can_undo(run)  # the DEMO-S3 assets are in a round copy now (brief 4.3, 9.7)
    with pytest.raises(ValidationError, match="Assets from this import are already in a round; it cannot be undone."):
        importer.undo_import(run)
    original = rounds_api.generate(cid)
    sheet_rows = _sheet_rows(load_workbook(io.BytesIO(original)))
    assert sheet_rows
    service = {"tech_initials": "DT1", "date_serviced": date.today()}
    saved = fill(original, [{"sheet": sh, "ref": ref, "set": {"result": "Pass", **service}} for sh, ref in sheet_rows])
    ret = returns_api.stage_return(cid, saved, world["user"])
    open_kinds = {e["kind"] for e in returns_api.review(ret)["exceptions"] if not e["resolution"]}
    assert open_kinds <= {"new_location"}, open_kinds  # typed rooms; classes without a rate line are billing's (4a5-1f)
    for e in returns_api.review(ret)["exceptions"]:
        if not e["resolution"]:
            returns_api.resolve(e["id"], "accept", world["user"])
    returns_api.approve(ret, world["user"])
    assert Round.objects.get(pk=rid).status == "approved"

    # Independent sum: the round's assets by class and variant, priced from the rates this test set.
    covered = Asset.objects.filter(asset_ref__in=[ref for _, ref in sheet_rows])
    expected = Counter()
    for a in covered:
        priced = prices.get((a.asset_class_id, a.rate_variant))
        if priced:
            expected[(a.asset_class.name, a.rate_variant, priced[0], priced[1])] += 1
    assert expected
    lines = BillingLine.objects.filter(round_id=rid)
    assert lines.count() == sum(expected.values())
    assert all(x.sor_code for x in lines)  # billing lines carry the SOR code
    assert {x.sor_code for x in lines} == {code for *_, code in expected}
    assert any(x.subsystem_name for x in lines)

    tpl = _upload(demo_client, "Demo billing summary", "billing_summary", "customer_defects_template.xlsx", "Defects", 10)
    for cell, source, kind in (("B4", "contract_number", "text"), ("B5", "total", "number")):
        TemplateHeaderCell.objects.create(template=tpl, cell=cell, source_key=source, output_type=kind)
    for letter, source, kind in (("B", "client_wo", "text"), ("C", "subsystem", "text"), ("D", "class", "text"),
                                 ("E", "variant", "text"), ("F", "sor_code", "text"), ("G", "count", "number"),
                                 ("H", "unit_price", "number"), ("I", "total", "number")):
        TemplateColumn.objects.create(template=tpl, letter=letter, source_key=source, output_type=kind)
    client.force_login(coordinator)
    resp = client.post("/customer-reports/fill/", {"kind": "billing_summary", "round": rid, "template": tpl.pk})
    assert resp.status_code == 200 and resp["Content-Type"].endswith("spreadsheetml.sheet")
    ws = load_workbook(io.BytesIO(resp.content))["Defects"]
    out = []
    for r in range(10, ws.max_row + 1):
        if ws.cell(row=r, column=4).value:
            out.append(tuple(ws.cell(row=r, column=c).value for c in range(2, 10)))
    got = Counter()
    for wo, sub, cls_name, variant, sor, count, unit, total in out:
        assert Decimal(str(count)) * Decimal(str(unit)) == Decimal(str(total))  # counts x rates
        got[(cls_name, variant or "", Decimal(str(unit)), sor)] += count
    assert got == expected
    grand = sum(Decimal(str(r[7])) for r in out)
    assert grand == sum(Decimal(str(k[2])) * n for k, n in expected.items())
    assert grand == billing_api.round_totals(rid)["subtotal"]
    from openpyxl.utils.datetime import to_excel

    header_total = ws["B5"].value  # the fictional template's B5 carries a date format; the stored number is the total
    header_total = to_excel(header_total) if hasattr(header_total, "isoformat") else header_total
    assert Decimal(str(header_total)) == grand and ws["B4"].value == contract.number

    # Handover with a per-level path: DEMO-S3 levels equal to the gap text `-` drop out with their separator.
    htpl = _upload(demo_client, "S3 handover", "round_handover", "customer_handover_template.xlsx", "Asset Data", 11)
    TemplateColumn.objects.create(template=htpl, letter="A", source_key="asset_ref")
    TemplateColumn.objects.create(template=htpl, letter="C", source_key="barcode")
    TemplateColumn.objects.create(template=htpl, letter="G", source_key="location_path", path_site_separator="-",
                                  path_level_separator="/", path_separator_2="/", path_separator_3="/",
                                  path_separator_4=" ")
    resp = client.post("/customer-reports/fill/", {"kind": "round_handover", "round": rid, "template": htpl.pk})
    assert resp.status_code == 200
    count = RoundResult.objects.filter(round_id=rid).count()
    sheet = _normalised_sheet(resp.content, "Asset Data", last_row=10 + count)
    paths = [sheet["cells"][f"G{r}"] for r in range(11, 11 + count)]
    assert all(p.startswith("Demo Harbour Works-") for p in paths) and not any("-/" in p or "//" in p for p in paths)
    assert any(" " in p.split("/")[-1] for p in paths)  # a room joins its area with a space
    _golden(update_golden, "customer_handover_s3_fill.json", sheet)


def test_12_completed_rounds(world, client, tmp_path):
    """Step 12 runs with its own site_ref field and deletes it at the end, pass or fail: fields are global and a
    leftover would add a column to every later workbook (stage 4a5-1 brief 7.15)."""
    from sara.core.models import Field

    created = not Field.objects.filter(role="site_ref").exists()
    if created:
        Field.objects.create(key="site_ref", label="Site asset ref", type="text", role="site_ref", audience="customer")
    try:
        _step_12(world, client, tmp_path)
    finally:
        if created:
            Field.objects.filter(role="site_ref").delete()


def _step_12(world, client, tmp_path):
    """Stage 4a5-1. A new site DEMO-S6 (ref prefix DS) gets its register with refs DS1..DS30, a round, work order
    numbers from a sheet, and a contractor's own completed workbook (tests/fixtures/build_completed_workbook.py).

    By hand: 30 assets; the numbers sheet gives Intruder C6-INT/K6-INT, CCTV C6-CCT/K6-CCT and `NA` (no number) for
    Access Control; its Fire Detection line has no rule: it is listed and the other lines save. The completed sheet has
    31 rows: DS1..DS28 with a result (5 `N` = Fail: DS4, DS8, DS12, DS16, DS20; 23 Pass), DS29 and DS30 with a blank
    result (not reported), and the new asset DS31 (Pass). So 29 results, 24 Pass and 5 Fail. A new asset added
    afterwards takes DS32."""
    from decimal import Decimal

    from django.contrib.auth.models import Group

    from sara.core.assets import create_asset
    from sara.core.models import AssetClass, ClassGroup, Field
    from sara.modules.register_import.models import ImportRun
    from sara.modules.completed_import.models import CompletedMapping
    from sara.modules.customer_reports.models import TemplateColumn
    from sara.modules.register_import import importer
    from tests.fixtures import build_completed_workbook as fx

    contract = Contract.objects.get(pk=world["contract"])
    demo_client = contract.client
    admin = get_user_model().objects.create_user("s6_admin")
    admin.groups.add(Group.objects.get(name="Admin"))
    coordinator = get_user_model().objects.get(username="cr_coordinator")
    f6 = Frequency.objects.get(code="6M")
    fx.build(tmp_path, contract.severity_scale.levels.first().name)

    # ---- the site, its prefix, its rules and rates ----
    s6 = Site.objects.create(client=demo_client, code="DEMO-S6", name="Demo Causeway Works", address="6 Example Street",
                             level1_name="Building", level2_name="Floor", level3_name="Area", level4_name="Room",
                             ref_prefix="DS")
    class_api.copy_presets_to_site(s6.pk)
    for sub in ("Intruder Detection", "Access Control", "CCTV"):
        group = ClassGroup.objects.get(name=sub, parent__isnull=True)
        rules_api.upsert_rule(contract_id=contract.pk, site_id=s6.pk, class_group_id=group.pk, frequency_id=f6.pk,
                              valid_from=date(2026, 1, 1), client_wo=f"OLD-{sub[:3].upper()}", contractor_wo="")
    for name, price in (("Demo PIR Detector", "18.50"), ("Demo Card Reader", "22.00"), ("Demo Fixed Camera", "26.00")):
        cls = AssetClass.objects.get(name=name)
        pricing_api.set_rate_line(contract_id=contract.pk, kind="service", asset_class_id=cls.pk, frequency_id=f6.pk,
                                  variant="", unit_price=Decimal(price), sor_code="S6-" + name[5:9].upper(),
                                  description=f"{name} service")

    # ---- the register (4a4), refs from the Site Ref column ----
    reg = tmp_path / "site_register_s6.xlsx"
    client.force_login(admin)
    run_id = _import_upload(client, s6, reg)
    from sara.modules.register_import.reader import read

    headings = read(reg.read_bytes(), "Register", 1).headings
    assign = {"Building": "level1", "Floor": "level2", "Area": "level3", "Room": "level4", "System": "subsystem",
              "Device Type": "class", "Make": "field:manufacturer", "Model": "field:model",
              "Barcode": "field:barcode", "Site Ref": "field:site_ref"}
    post = {"action": "save", "heading_row": 1, "name": "S6 register", "gap_text": "-", "n": len(headings),
            "repeated_barcodes": "refuse"}
    for i, h in enumerate(headings):
        post[f"heading-{i}"], post[f"target-{i}"] = h, assign[h]
    resp = client.post(f"/register-import/{run_id}/map/", post)
    assert resp.status_code == 302, resp.context and (resp.context.get("errors"), resp.context.get("error"))
    run = ImportRun.objects.get(pk=run_id)
    sheet, plan = importer.plan_for(run)
    assert plan.rows_read == 30 and not plan.unresolved, (plan.unresolved, plan.pending_classes)
    assert client.post(f"/register-import/{run_id}/preview/", {"action": "import"}).status_code == 302
    assets = Asset.objects.filter(site=s6)
    assert assets.count() == 30
    assert {a.value("site_ref") for a in assets} == {f"DS{n}" for n in range(1, 31)}
    s6.refresh_from_db()
    assert s6.next_ref_number == 31

    # ---- round, numbers (2.5), one copy ----
    rid = rounds_api.plan_round(s6.pk, contract.pk, "S6 2027", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    assert {r["client_wo"] for r in rules_api.round_number_rows(rid)} == {"OLD-INT", "OLD-ACC", "OLD-CCT"}
    url = f"/completed-import/round/{rid}/numbers/"
    client.force_login(coordinator)
    resp = client.post(url, {"action": "upload", "file": _fx_upload(tmp_path / "numbers_s6.xlsx")})
    assert resp.status_code == 302
    page = url + "?" + resp["Location"].split("?")[1]
    cols = {"sheet": "WO numbers", "heading_row": 1, "subsystem": "System", "frequency": "Interval",
            "client": "Customer WO", "contractor": "Contractor WO"}
    resp = client.post(page, {"action": "preview", **cols})  # the Fire Detection line has no rule: listed, no block
    assert resp.status_code == 200 and not resp.context["problems"]
    assert resp.context["notes"] == ["No rule for Fire Detection 6M."] and b"Save numbers" in resp.content
    resp = client.post(page, {"action": "save", **cols})  # the matched lines save with the no-rule line still in
    assert resp.status_code == 302, resp.context and resp.context.get("problems")
    got = {r["subsystem"]: (r["client_wo"], r["contractor_wo"]) for r in rules_api.round_number_rows(rid)}
    assert got == {"Intruder Detection": ("C6-INT", "K6-INT"), "Access Control": ("", ""), "CCTV": ("C6-CCT", "K6-CCT")}
    cid = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])[0]

    # ---- the completed workbook (3) ----
    url = f"/completed-import/round/{rid}/completed/"
    done = tmp_path / "completed_s6.xlsx"
    resp = client.post(url, {"action": "upload", "file": _fx_upload(done)})
    assert resp.status_code == 302
    page = url + "?" + resp["Location"].split("?")[1]
    heads = read(done.read_bytes(), "Done", 2).headings
    cmap = {"Ref No": "site_ref", "Building": "level1", "Floor": "level2", "Area": "level3", "Room": "level4", "System": "subsystem", "Device Type": "asset_class", "Model No": "model",
            "Outcome": "result", "Done By": "tech_initials", "Comments": "defect_description", "Priority": "defect_severity",
            "Follow-up": "defect_needs_inspection"}
    body = {"form": "map", "sheet": "Done", "heading_row": 2,
            "service_date": date.today().isoformat(), "save_as": "S6 done", "action": "stage"}
    for i, h in enumerate(heads):
        body[f"target-{i}"] = cmap[h]
    body.update({"vsrc-0": "n", "vtarget-0": "Fail - defect raised", "vsrc-1": "y", "vtarget-1": "Pass"})
    resp = client.post(page, body)
    assert resp.status_code == 302, resp.context and (resp.context.get("errors"), resp.context.get("summary"))
    ret = Return.objects.get(copy_id=cid)
    assert ret.source == "completed" and ret.status == "staged"
    rv = returns_api.review(ret.pk)
    assert len(rv["new_assets"]) == 1
    open_ = [e for e in rv["exceptions"] if not e["resolution"]]
    kinds = sorted({(e["kind"], tuple(e.get("actions", ()))) for e in open_})
    for e in open_:
        returns_api.resolve(e["id"], "accept" if "accept" in e.get("actions", ("accept",)) else e["actions"][0],
                            coordinator)
    assert returns_api.review(ret.pk)["summary"]["exceptions_left"] == 0, kinds
    assert CompletedMapping.objects.filter(client=demo_client, name="S6 done").exists()
    returns_api.approve(ret.pk, coordinator)
    assert Round.objects.get(pk=rid).status == "approved"

    # ---- afterwards ----
    results = RoundResult.objects.filter(round_id=rid)
    ref_of = {r.asset.value("site_ref"): r for r in results}
    assert len(ref_of) == 29, (kinds, [e["message"] for e in rv["exceptions"] if e["kind"] == "bad_value"][:2],
                               sorted(r.result for r in results))
    assert ref_of["DS4"].result == "Fail - defect raised" and ref_of["DS1"].result == "Pass"
    assert ref_of["DS31"].result == "Pass" and "DS29" not in ref_of and "DS30" not in ref_of
    assert Asset.objects.get(site=s6, values__site_ref="DS3").value("model") == "M-200"
    lines = BillingLine.objects.filter(round_id=rid)
    assert lines.exists()
    by_class = {}
    for x in lines:
        by_class.setdefault(x.subsystem_name, set()).add((x.client_wo, x.contractor_wo))
    assert by_class.get("CCTV") <= {("C6-CCT", "K6-CCT")} and by_class.get("Intruder Detection") <= {("C6-INT", "K6-INT")}
    assert by_class.get("Access Control", {("", "")}) <= {("", "")}
    from sara.modules.reports import data as report_data

    rep = report_data.service_summary(s6.client_id, contract_id=contract.pk, site_ids=[s6.pk])
    rows = rep["sections"][0]["rows"]
    # by hand from the fixture: 28 reported rows + the new DS31 = 29 serviced, 5 of them Fail (DS4, 8, 12, 16, 20)
    assert rows[-1][0] == "Total" and rows[-1][5:] == [29, 24, 5, 0], rows[-1]
    assert Defect.objects.filter(round_id=rid).count() == 5
    htpl = _upload(demo_client, "S6 handover", "round_handover", "customer_handover_template.xlsx", "Asset Data", 11)
    TemplateColumn.objects.create(template=htpl, letter="A", source_key="asset_ref")
    resp = client.post("/customer-reports/fill/", {"kind": "round_handover", "round": rid, "template": htpl.pk})
    assert resp.status_code == 200
    new = create_asset(s6.pk, Asset.objects.filter(site=s6).first().location_id,
                       AssetClass.objects.get(name="Demo Fixed Camera").pk, {})
    assert new.value("site_ref") == "DS32"


def _fx_upload(path):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(path.name, path.read_bytes())


def test_13_plan_and_filter(world, client):
    """Stage 4a5-1b. A Coordinator plans a round on the Plan a round screen, then a customer handover template leaves
    out the rows of one class through the editor panel; the billing summary still counts them.

    By hand: the step 4 round (world["round_id"]) has 8 results. The class of its first result gets client class code
    NA; the handover then holds the results of the other classes only, and the fill report's left_out is the number of
    results of that class."""
    from sara.core.models import ClientClassCode
    from sara.modules.customer_reports.models import CustomerTemplate, TemplateColumn

    site = Site.objects.get(code="DEMO-S1")
    contract = Contract.objects.get(pk=world["contract"])
    coordinator = get_user_model().objects.get(username="cr_coordinator")
    client.force_login(coordinator)

    # ---- plan a round on the screen ----
    before = set(Round.objects.values_list("pk", flat=True))
    resp = client.post("/rounds/new/", {"site": site.pk, "contract": contract.pk, "period_label": "Step 13",
                                        "frequencies": ["6M"], "planned_start": "2027-02-01",
                                        "planned_end": "2027-02-28"}, follow=True)
    planned = Round.objects.exclude(pk__in=before).get()
    assert resp.redirect_chain[-1][0] == f"/rounds/{planned.pk}/" and planned.period_label == "Step 13"
    numbers = planned.round_work_orders.count() if hasattr(planned, "round_work_orders") else None
    from sara.modules.work_order_rules import api as wo_api
    count = len(wo_api.round_numbers(planned.pk))
    assert f"Round planned: {count} work order numbers set." in resp.content.decode()
    if numbers is not None:
        assert numbers == count

    # ---- the filter ----
    rid = world["round_id"]
    results = list(RoundResult.objects.filter(round_id=rid).select_related("asset__asset_class"))
    cls = results[0].asset.asset_class
    ClientClassCode.objects.update_or_create(client=site.client, asset_class=cls, defaults={"code": "NA"})
    dropped = sum(1 for r in results if r.asset.asset_class_id == cls.pk)
    assert 0 < dropped < len(results)
    tpl = _upload(site.client, "S13 handover", "round_handover", "customer_handover_template.xlsx", "Asset Data", 11)
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    TemplateColumn.objects.create(template=tpl, letter="D", source_key="class")
    assert client.post(f"/customer-reports/{tpl.pk}/filter/", {"filter_source": "client_class_code",
                                                                "filter_values": "na"}).status_code == 302
    tpl = CustomerTemplate.objects.get(pk=tpl.pk)
    assert tpl.filter_source == "client_class_code" and tpl.filter_values == ["na"]
    resp = client.post("/customer-reports/fill/", {"kind": "round_handover", "round": rid, "template": tpl.pk})
    assert resp.status_code == 200
    ws = load_workbook(io.BytesIO(resp.content))["Asset Data"]
    shown = [ws.cell(row=r, column=4).value for r in range(11, 11 + len(results))]
    kept = [v for v in shown if v]
    assert len(kept) == len(results) - dropped and cls.name not in kept
    page = client.get("/customer-reports/fill/?report=last").content.decode()
    assert f"{dropped} row{'s' if dropped != 1 else ''} left out: Client class code is na." in page

    # billing still counts the class
    refs_of_class = {r.asset.asset_ref for r in results if r.asset.asset_class_id == cls.pk}
    billed = {line.get("asset_ref") for line in billing_api.lines_for_round(rid)}
    assert refs_of_class & billed, "billing lost the filtered class"  # the new asset is not billed, the rest are


def test_14_fix_rows_on_review(world, client):
    """Stage 4a5-1e. A coordinator fixes staged rows on the review page and approves: three Fail rows that only say
    'No access to cell' become Not tested - no access in one step, a real defect gets its labour, a severity that is not on
    the contract's scale is picked from the scale.

    By hand: six rows are reported on a new round. Rows 1 to 3 fail with 'No access to cell' and no labour; row 4 fails
    with 'Bracket cracked' and no labour; row 5 fails with labour and severity 'Enormous'; row 6 passes. Before the fixes
    the return has open missing_required (rows 1 to 4) and bad_value (row 5) exceptions. After them the handover lists
    rows 1 to 3 as Not tested - no access (3 rows), and the open defects of the round are rows 4 and 5 only (2)."""
    from django.urls import reverse

    from sara.modules.customer_reports import rows as customer_rows

    site = Site.objects.get(code="DEMO-S1")
    contract = Contract.objects.get(number="DEMO-001")
    coordinator = get_user_model().objects.get(username="cr_coordinator")
    client.force_login(coordinator)
    valid = contract.severity_scale.levels.order_by("rank").first().name

    rid = rounds_api.plan_round(site.pk, contract.pk, "Step 14", ["6M"], date(2027, 6, 1), date(2027, 6, 30))
    (cid,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    original = rounds_api.generate(cid)
    rows = _sheet_rows(load_workbook(io.BytesIO(original)))
    assert len(rows) >= 6
    service = {"tech_initials": "DT1", "date_serviced": date.today()}
    fail = {"result": "Fail - defect raised", **service}
    sets = [
        {**fail, "defect_description": "No access to cell", "defect_severity": valid},
        {**fail, "defect_description": "No access to cell", "defect_severity": valid},
        {**fail, "defect_description": "No access to cell", "defect_severity": valid},
        {**fail, "defect_description": "Bracket cracked", "defect_severity": valid},
        {**fail, "defect_description": "Lens cracked", "defect_severity": "Enormous", "defect_labour": "1 hour"},
        {"result": "Pass", **service},
    ]
    saved = fill(original, [{"sheet": sheet, "ref": ref, "set": s} for (sheet, ref), s in zip(rows[:6], sets)])
    ret = returns_api.stage_return(cid, saved, coordinator)
    refs = [ref for _, ref in rows[:6]]

    def row_of(index):
        from sara.modules.returns.models import ReturnRow
        return ReturnRow.objects.get(return_ref_id=ret, asset__asset_ref=refs[index])

    def open_on(index, kind):
        return ReturnException.objects.filter(return_ref_id=ret, row=row_of(index), kind=kind, resolution="")

    assert all(open_on(i, "missing_required").exists() for i in range(4)) and open_on(4, "bad_value").exists()
    assert not open_on(5, "missing_required").exists()

    # (a) the three no-access rows in one step
    first = open_on(0, "missing_required").get()
    resp = client.post(reverse("returns:no_access", args=[ret, row_of(0).pk]),
                       {"apply_to_similar": "1", "apply_to_similar_of": first.pk}, follow=True)
    assert "Changed to no access: 3 row(s)." in [str(m) for m in resp.context["messages"]]
    assert [row_of(i).cells["result"] for i in range(3)] == ["Not tested - no access"] * 3
    assert not any(open_on(i, k).exists() for i in range(3) for k in ("missing_required", "bad_value"))

    # (b) labour on the real defect; (c) a valid severity
    resp = client.post(reverse("returns:correct", args=[ret, row_of(3).pk]), {"v_defect_labour": "2 hours"}, follow=True)
    assert "Saved: 1 row(s) changed." in [str(m) for m in resp.context["messages"]]
    resp = client.post(reverse("returns:correct", args=[ret, row_of(4).pk]), {"v_defect_severity": valid}, follow=True)
    assert "Saved: 1 row(s) changed." in [str(m) for m in resp.context["messages"]]
    assert not ReturnException.objects.filter(return_ref_id=ret, resolution="", kind__in=(
        "missing_required", "bad_value")).exists()
    history = client.get(reverse("returns:return_detail", args=[ret])).content.decode()
    assert f"Row {row_of(3).row_number}: Labour required" in history and "Not tested - no access" in history

    # the rest of the return is not part of this step: resolve whatever else is open, then approve
    for e in ReturnException.objects.filter(return_ref_id=ret, resolution=""):
        action = "accept" if "accept" in e.actions else e.actions[0]
        returns_api.resolve(e.pk, action, coordinator)
    returns_api.approve(ret, coordinator)

    handover = customer_rows.round_handover(rid).rows
    by_ref = {r["asset_ref"]: r["result"] for r in handover}
    assert [by_ref[refs[i]] for i in range(3)] == ["Not tested - no access"] * 3
    assert by_ref[refs[3]] == by_ref[refs[4]] == "Fail - defect raised"
    defects = Defect.objects.filter(round_id=rid)
    assert sorted(d.asset.asset_ref for d in defects) == sorted([refs[3], refs[4]]) and defects.count() == 2
    report = customer_rows.defects({"site_id": site.pk}).rows
    assert sorted(r["asset_ref"] for r in report if r["round_period"] == "Step 14") == sorted([refs[3], refs[4]])


def test_15_reference_sheets(world, client, tmp_path):
    """Stage 4a5-2. A classification sheet and a job plan sheet (fictional, names unlike SARA's) are imported on their
    screens; a defect category runs from the copy to the defect report.

    By hand: the classification sheet has one row, code CCTV-CAM-01 (client code of Demo Fixed Camera) with Barcode Y,
    Make Y, Model N, Serial Y: after it that class needs a barcode, make and serial, not a model. The job plan sheet has a
    4-row title block above heading row 5 and six rows, all for sub-system `Video`: `Camera` 6 Monthly tasks 2, 1, 3
    (`Clean lens`, `Check focus`, `Check housing`; 3 is inactive) and `Controller/Expanders` 6 Monthly tasks 1, 2
    (`Check power`, `Check tamper`). `Camera` is mapped to Demo Fixed Camera and Demo Recorder, `Controller/Expanders` to
    Demo Card Reader and Demo Door Controller. So each of the four classes has one 6M list at DEMO-S1 and the lists of
    a source are identical: the camera ones ['Check focus', 'Clean lens'], the controller ones ['Check power',
    'Check tamper']. The next copy's Tasks tab shows them in that order. A contract with a category list `Safety Related`
    / `Equipment Reliability` gets a Defect category column on the next copy; one failed row with `Safety Related`
    approves to one defect with that category, the defect report row shows it and a category off the list is a bad value."""
    from django.contrib.auth.models import Group
    from django.core.files.uploadedfile import SimpleUploadedFile

    from sara.core.models import AssetClass, ClientClassCode, ValueList, ValueListGroup, ValueListItem
    from sara.modules.class_library import api as lib
    from sara.modules.completed_import.models import CompletedMapping
    from sara.modules.customer_reports import rows as customer_rows
    from sara.modules.register_import.tests.xlsx import workbook

    site = Site.objects.get(code="DEMO-S1")
    contract = Contract.objects.get(pk=world["contract"])
    coordinator = get_user_model().objects.get(username="cr_coordinator")
    client.force_login(coordinator)
    camera, recorder = (AssetClass.objects.get(name=n) for n in ("Demo Fixed Camera", "Demo Recorder"))
    reader, door = (AssetClass.objects.get(name=n) for n in ("Demo Card Reader", "Demo Door Controller"))
    six, twelve = Frequency.objects.get(months=6), Frequency.objects.get(months=12)

    # ---- the classification sheet ----
    code, _ = ClientClassCode.objects.update_or_create(client=site.client, asset_class=camera,
                                                       defaults={"code": "CCTV-CAM-01", "barcode_required": False,
                                                                 "make_required": False, "model_required": True,
                                                                 "serial_required": False})
    head = ["Asset Class Structure ID", "System", "Sub-System", "Asset Type", "Group (Y/N)", "Barcode (Y/N)",
            "Make", "Model", "Serial No."]
    data = workbook([head, ["CCTV-CAM-01", "Security", "Video", "Camera Unit", "N", "Y", "Y", "N", "Y"]])
    resp = client.post("/reference-import/classification/", {"client": site.client_id,
                                                              "file": SimpleUploadedFile("class.xlsx", data)})
    assert resp.status_code == 302
    url = resp["Location"]
    post = {"columns_posted": "1", "client": site.client_id, "sheet": "Register", "heading_row": "1",
            "col_code": "Asset Class Structure ID", "col_barcode": "Barcode (Y/N)", "col_make": "Make",
            "col_model": "Model", "col_serial": "Serial No."}
    assert client.post(url, {**post, "action": "preview"}).status_code == 200
    code.refresh_from_db()
    assert not code.barcode_required  # a preview writes nothing
    assert client.post(url, {**post, "action": "apply"}).status_code == 302
    code.refresh_from_db()
    assert (code.barcode_required, code.make_required, code.model_required, code.serial_required) == (
        True, True, False, True)

    # ---- the job plan sheet, heading row 5 under a title block ----
    jp_head = ["Sub-System", "Asset Type", "Maintenance Type", "TaskNo", "Task Description", "Active Task"]
    data = workbook([jp_head,
                     ["Video", "Camera", "6 Monthly", "2", "Clean lens", "Yes"],
                     ["Video", "Camera", "6 Monthly", "1", "Check focus", "Yes"],
                     ["Video", "Camera", "6 Monthly", "3", "Check housing", "No"],
                     ["Video", "Controller/Expanders", "6 Monthly", "1", "Check power", "Yes"],
                     ["Video", "Controller/Expanders", "6 Monthly", "2", "Check tamper", "Yes"]], title_rows=4)
    resp = client.post("/reference-import/task-lists/", {"client": site.client_id, "site": [site.pk],
                                                         "file": SimpleUploadedFile("jobplan.xlsx", data)})
    assert resp.status_code == 302
    url = resp["Location"]
    post = {"columns_posted": "1", "client": site.client_id, "site": [site.pk], "sheet": "Register", "heading_row": "5",
            "col_subsystem": "Sub-System", "col_asset_type": "Asset Type", "col_frequency": "Maintenance Type",
            "col_task_no": "TaskNo", "col_task_text": "Task Description", "col_active": "Active Task"}
    assert client.post(url, {**post, "action": "resolve"}).status_code == 200
    pick = {**post, "resolve_posted": "1", "freq_0": six.pk, "cls_0": [camera.pk, recorder.pk],
            "cls_1": [reader.pk, door.pk]}
    before = lib.list_task_lists([camera.pk, recorder.pk, reader.pk, door.pk], site.pk)
    assert client.post(url, {**pick, "action": "preview"}).status_code == 200
    assert lib.list_task_lists([camera.pk, recorder.pk, reader.pk, door.pk], site.pk) == before  # a preview writes nothing
    assert client.post(url, {**pick, "action": "apply", "replace": "1"}).status_code == 302  # the demo site has lists
    mine = {(d["asset_class_id"], d["frequency_id"]): d["tasks"]
            for d in lib.list_task_lists([camera.pk, recorder.pk, reader.pk, door.pk], site.pk) if d["source"] == "site"}
    assert mine[(camera.pk, six.pk)] == mine[(recorder.pk, six.pk)] == ["Check focus", "Clean lens"]
    assert mine[(reader.pk, six.pk)] == mine[(door.pk, six.pk)] == ["Check power", "Check tamper"]
    was = {(x["asset_class_id"], x["frequency_id"]): x["tasks"] for x in before if x["source"] == "site"}
    assert {k: v for k, v in mine.items() if k[1] == twelve.pk} == {k: v for k, v in was.items() if k[1] == twelve.pk}

    # ---- the next copy's Tasks tab ----
    rid = rounds_api.plan_round(site.pk, contract.pk, "Step 15", ["6M"], date(2027, 8, 1), date(2027, 8, 31))
    (cid,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    original = rounds_api.generate(cid)
    tasks_ws = load_workbook(io.BytesIO(original))["Tasks"]
    shown = {}
    for r in range(2, tasks_ws.max_row + 1):
        shown.setdefault(tasks_ws.cell(row=r, column=2).value, []).append(tasks_ws.cell(row=r, column=5).value)
    cameras = [v for k, v in shown.items() if k and "Fixed Camera" in k]
    assert cameras and all(v == ["Check focus", "Clean lens"] for v in cameras)

    # ---- the completed import maps the site ref like any column (step 12 did it) ----
    assert not hasattr(CompletedMapping, "site_ref_heading")
    assert CompletedMapping.objects.filter(client=site.client, name="S6 done").exists()

    # ---- a defect category from the copy to the defect report ----
    group = ValueListGroup.objects.create(name="Step 15 lists")
    vl = ValueList.objects.create(group=group, key="s15_categories", name="Step 15 categories")
    for i, v in enumerate(("Safety Related", "Equipment Reliability"), start=1):
        ValueListItem.objects.create(value_list=vl, value=v, order=i)
    contract.defect_category_list = vl
    contract.save()
    try:
        original = rounds_api.generate(cid)
        ws = load_workbook(io.BytesIO(original))
        assert "SARA_DefectCategories" in ws.defined_names
        rows = _sheet_rows(ws)
        sheet, ref = rows[0]
        service = {"tech_initials": "DT1", "date_serviced": date.today()}
        level = contract.severity_scale.levels.order_by("rank").first().name
        fail = {"result": "Fail - defect raised", **service, "defect_description": "Housing cracked",
                "defect_severity": level, "defect_labour": "1 hour"}
        saved = fill(original, [{"sheet": sheet, "ref": ref, "set": {**fail, "defect_category": "Weather"}}])
        ret = returns_api.stage_return(cid, saved, coordinator)
        bad = ReturnException.objects.get(return_ref_id=ret, kind="bad_value")
        assert "Defect category: 'Weather' is not a valid Defect category." in bad.message
        returns_api.correct_row(bad.row_id, {"defect_category": "Safety Related"}, coordinator)
        assert not ReturnException.objects.filter(return_ref_id=ret, kind="bad_value", resolution="").exists()
        for e in ReturnException.objects.filter(return_ref_id=ret, resolution=""):
            returns_api.resolve(e.pk, "accept" if "accept" in e.actions else e.actions[0], coordinator)
        returns_api.approve(ret, coordinator)
        defect = Defect.objects.get(round_id=rid)
        assert defect.category == "Safety Related"
        report = [r for r in customer_rows.defects({"site_id": site.pk}).rows if r["round_period"] == "Step 15"]
        assert [r["defect_category"] for r in report] == ["Safety Related"]
    finally:
        contract.defect_category_list = None
        contract.save()


def test_16_setup_in_shell(world, client):
    """Stage 4b-1. An Admin-role user (not a superuser) sets up through shell URLs only, and nothing goes to /admin/.

    By hand: a class tree of three levels (Step16 System > Step16 Sub-system > Step16 Camera class); a value list
    `Step16 Colours` in group `Step16 Lists` with items red, green, blue reordered to blue, red, green; a list field
    `step16-colour` using it, restricted to the Step16 Sub-system; a frequency 5M; a severity scale `Step16 Scale` with
    four levels ranked 1 to 4; a technician ZZ; and the company name `Step16 Co`, which shows in the header."""
    from django.contrib.auth.models import Group

    from sara.core.models import (AssetClass, ClassGroup, CompanyDetails, Field, SeverityScale, Technician, ValueList,
                                  ValueListGroup)

    user = get_user_model().objects.create_user("s16_admin", password="***")
    # The brief names a coordinator, but spec 2 (roles.ADMIN_ONLY) reserves the class tree, fields and value lists
    # for Admin. A non-superuser Admin is used; widening the role is Caleb's decision.
    user.groups.add(Group.objects.get(name="Admin"))
    assert not user.is_superuser
    client.force_login(user)
    seen = []

    def post(url, data, fetch=False):
        seen.append(url)
        return client.post(url, data, HTTP_X_REQUESTED_WITH="fetch") if fetch else client.post(url, data)

    tree = "/class-library/class-tree/"
    post(tree, {"_action": "add_child", "kind": "group", "name": "Step16 System"})
    system = ClassGroup.objects.get(name="Step16 System")
    post(tree, {"_action": "add_child", "kind": "group", "parent": system.pk, "name": "Step16 Sub-system"})
    sub = ClassGroup.objects.get(name="Step16 Sub-system")
    post(tree, {"_action": "add_child", "kind": "leaf", "parent": sub.pk, "name": "Step16 Camera class"})
    assert AssetClass.objects.get(name="Step16 Camera class").group == sub and sub.parent == system

    post("/class-library/value-lists/groups/", {"_action": "add", "name": "Step16 Lists"})
    vgroup = ValueListGroup.objects.get(name="Step16 Lists")
    post("/class-library/value-lists/", {"_action": "add", "group": vgroup.pk, "key": "step16-colours",
                                         "name": "Step16 Colours"})
    vlist = ValueList.objects.get(key="step16-colours")
    items = f"/class-library/value-lists/{vlist.pk}/"
    for v in ("red", "green", "blue"):
        post(items, {"_action": "add", "value": v})
    by_value = {i.value: i.pk for i in vlist.items.all()}
    order = [by_value["blue"], by_value["red"], by_value["green"]]
    assert post(items, {"_action": "reorder", "ids": ",".join(map(str, order))}, fetch=True).status_code == 200
    assert [i.value for i in vlist.items.all()] == ["blue", "red", "green"]

    post("/class-library/fields/", {"_action": "add", "key": "step16-colour", "label": "Step16 colour", "type": "list",
                                    "value_list": vlist.pk, "audience": "customer", "applies_to_groups": [sub.pk]})
    assert list(Field.objects.get(key="step16-colour").applies_to_groups.all()) == [sub]

    post("/class-library/frequencies/", {"_action": "add", "code": "5M", "months": 5})
    assert Frequency.objects.filter(code="5M", months=5).exists()

    post("/setup/severity-scales/", {"_action": "add", "name": "Step16 Scale"})
    scale = SeverityScale.objects.get(name="Step16 Scale")
    for rank in (1, 2, 3, 4):
        post(f"/setup/severity-scales/{scale.pk}/", {"_action": "add", "rank": rank, "name": f"Level {rank}",
                                                     "target_response_hours": rank * 8})
    assert [lv.rank for lv in scale.levels.all()] == [1, 2, 3, 4]

    post("/setup/technicians/", {"_action": "add", "initials": "ZZ", "name": "Zed Zed"})
    assert Technician.objects.filter(initials="ZZ").exists()

    post("/setup/company/", {"name": "Step16 Co", "quote_prefix": "Q-", "quote_validity_days": 30})
    assert CompanyDetails.load().name == "Step16 Co"
    assert "Step16 Co" in client.get("/").content.decode()
    assert not any(u.startswith("/admin/") for u in seen)


def test_17_contracts_in_shell(world, client):
    """Stage 4b-2. A non-superuser Admin and a non-superuser Coordinator do the Stage 1 acceptance and the Stage 2b
    site setup through shell URLs, then generate a round workbook. Nothing goes to /admin/.

    Admin: a class tree (System > Sub-system > Step17 Camera class), a frequency 3M is reused from the seed if present.
    Coordinator: client, contract, 2 sites with level names, a location tree, an asset, rates, a work order rule,
    a labour role rate, then plan, allocate and generate.
    By hand this is the whole of 'set a customer up'; the class task list is the one thing with no create screen
    (stage 4b-1 edits a list that exists), so it is created as data, not through a request."""
    from django.contrib.auth.models import Group


    from sara.core.models import AssetClass, ClassGroup, Client, SeverityScale
    from sara.modules.class_library.models import TaskList
    from sara.modules.pricing.models import RateLine
    from sara.modules.work_order_rules.models import WorkOrderRule

    User = get_user_model()
    admin = User.objects.create_user("s17_admin", password="***")
    admin.groups.add(Group.objects.get(name="Admin"))
    coord = User.objects.create_user("s17_coord", password="***")
    coord.groups.add(Group.objects.get(name="Coordinator"))
    assert not admin.is_superuser and not coord.is_superuser
    seen = []

    def post(url, data):
        seen.append(url)
        r = client.post(url, data)
        assert r.status_code in (200, 302), (url, r.status_code)
        assert r.status_code == 302, (url, data, r.content.decode()[-1500:])
        return r

    client.force_login(admin)
    tree = "/class-library/class-tree/"
    post(tree, {"_action": "add_child", "kind": "group", "name": "Step17 System"})
    system = ClassGroup.objects.get(name="Step17 System")
    post(tree, {"_action": "add_child", "kind": "group", "parent": system.pk, "name": "Step17 Sub-system"})
    sub = ClassGroup.objects.get(name="Step17 Sub-system")
    post(tree, {"_action": "add_child", "kind": "leaf", "parent": sub.pk, "name": "Step17 Camera class"})
    camera = AssetClass.objects.get(name="Step17 Camera class")
    f3 = Frequency.objects.filter(code="3M").first() or Frequency.objects.create(code="3M", months=3)
    TaskList.objects.create(asset_class=camera, frequency=f3, site=None, tasks=["Check view", "Clean lens"])

    client.logout()
    client.force_login(coord)
    post("/contracts/clients/", {"_action": "panel", "pk": "new", "code": "S17", "name": "Step17 Client"})
    cl = Client.objects.get(code="S17")
    preset = SeverityScale.objects.filter(is_preset=True).first()
    post("/setup/severity-scales/", {"_action": "add", "name": "S17 Scale", "source_preset": preset.pk})
    scale = SeverityScale.objects.get(name="S17 Scale")
    post("/contracts/contracts/", {"_action": "panel", "pk": "new", "client": cl.pk, "number": "S17-001",
                                   "name": "Step17 contract", "status": "active", "gst_setting": "exclusive",
                                   "severity_scale": scale.pk})
    scale.refresh_from_db()
    assert scale.contract.number == "S17-001"
    contract = Contract.objects.get(number="S17-001")
    for code in ("S17A", "S17B"):
        post("/contracts/sites/", {"_action": "panel", "pk": "new", "client": cl.pk, "code": code, "name": f"Site {code}",
                                   "level1_name": "Building", "level2_name": "Floor", "level3_name": "Room",
                                   "ref_prefix": code})
    site = Site.objects.get(code="S17A")
    assert (site.level1_name, site.level2_name) == ("Building", "Floor")
    post(f"/contracts/locations/?site={site.pk}", {"_action": "add", "level1": "Main building", "level2": "Ground floor"})
    ground = Location.objects.get(site=site, level1="Main building", level2="Ground floor")
    post("/contracts/assets/", {"_action": "panel", "pk": "new", "site": site.pk, "asset_class": camera.pk,
                                "location": ground.pk})
    assert Asset.objects.filter(site=site, asset_class=camera).count() == 1
    post("/pricing/rate-lines/", {"_action": "add", "contract": contract.pk, "kind": "service",
                                  "asset_class": camera.pk, "frequency": f3.pk, "unit_price": "12.50"})
    assert RateLine.objects.filter(contract=contract).exists()
    post("/work-order-rules/", {"_action": "add", "contract": contract.pk, "site": site.pk, "class_group": sub.pk,
                                "frequency": f3.pk, "client_wo": "WO-17", "valid_from": "2027-01-01",
                                "billable": "on", "billing_mode": "per_asset"})
    assert WorkOrderRule.objects.filter(contract=contract, client_wo="WO-17").exists()

    post("/rounds/new/", {"site": site.pk, "contract": contract.pk, "period_label": "S17 2027", "frequencies": ["3M"],
                          "planned_start": "2027-03-01", "planned_end": "2027-03-31"})
    rnd = Round.objects.get(period_label="S17 2027")
    post(f"/rounds/{rnd.pk}/allocate/", {"copies": "1", "technicians-0": "AA", "by-0": "all"})
    shown = post(f"/rounds/{rnd.pk}/generate/", {})
    copy = WorkbookCopy.objects.filter(round=rnd).first()
    msgs = [str(m) for m in get_messages(shown.wsgi_request)]
    assert copy is not None and copy.file, msgs
    assert client.get(f"/rounds/copy/{copy.pk}/download/").status_code == 200
    assert not any(u.startswith("/admin/") for u in seen)


# Step 18 (stage 4c): a coordinator quotes the failed assets' defects.

def test_18_quote(world, client):
    """Stage 4c. From the scenario's open defects at DEMO-S1 (first contract), a coordinator builds a quote with a remedial line,
    a labour line in an after-hours band and a part, leaves one needs_inspection defect off, issues it with a client reference,
    and approves it; the quoted defects are approved.

    By hand: remedial 150.00 x 2 = 300.00; labour: contract rate for the role, all bands, 100.00 x after-hours 1.5 = 150.00 an
    hour, 2 hours (minimum 1) = 300.00; part: cost 40.00 + 10% = 44.00 x 3 = 132.00. Subtotal 732.00, GST (added) 73.20,
    total 805.20."""
    from django.contrib.auth.models import Group

    from sara.core.models import ClassGroup
    from sara.modules.pricing.models import ContractLabourRate, LabourClass, LabourRole, RateLine, WorkType
    from sara.modules.quotes import outputs
    from sara.modules.quotes.models import Quote

    site = Site.objects.get(code="DEMO-S1")
    contract = Contract.objects.get(number="DEMO-001")
    contract.gst_setting, contract.parts_markup_pct, contract.require_client_ref = "exclusive", Decimal("10"), True
    contract.save()
    mine = list(Defect.objects.filter(status="open", round__contract=contract, asset__site=site, needs_inspection=False)
                .order_by("pk"))
    assert len(mine) >= 2
    quoted, left = mine[0], mine[1]
    inspect = Defect.objects.create(asset=quoted.asset, round=quoted.round, severity=quoted.severity,
                                    description="Bracket may be loose", needs_inspection=True)
    rl = RateLine.objects.update_or_create(contract=contract, kind="remedial", asset_class=quoted.asset.asset_class,
                                           frequency=None, variant="", defaults=dict(
                                           unit_price=Decimal("150.00"), description="Replace bracket"))[0]
    role = LabourRole.objects.create(labour_class=LabourClass.objects.get_or_create(name="S18 Tech")[0], name="S18 Technician",
                                     default_rate=Decimal("80"), min_charge_hours=Decimal("1"))
    after = WorkType.objects.create(name="S18 After hours", multiplier=Decimal("1.5"))
    ContractLabourRate.objects.create(contract=contract, role=role, work_type=None, explicit_rate=Decimal("100"))

    user = get_user_model().objects.create_user("s18_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    seen = []

    def post(url, data):
        seen.append(url)
        r = client.post(url, data)
        assert r.status_code == 302, (url, data, r.content.decode()[-1500:])
        return r

    page = client.get(f"/quotes/new/?contract={contract.pk}&site={site.pk}").content.decode()
    assert "To be quoted after inspection" in page and "Bracket may be loose" in page
    assert f'name="defect" value="{inspect.pk}"' not in page  # it has no tick box
    r = post("/quotes/new/", {"contract": contract.pk, "site": site.pk, "defect": [quoted.pk], "create": "1"})
    quote = Quote.objects.get()
    assert r["Location"] == f"/quotes/{quote.pk}/" and quote.status == "draft"
    url = f"/quotes/{quote.pk}/"
    post(url, {"_action": "add_defects", "defect": [inspect.pk]})  # refused with a message, nothing added
    assert quote.quote_defects.count() == 1
    post(url, {"_action": "add_line", "kind": "remedial", "defect": quoted.pk, "qty": "2", "rate_line": rl.pk})
    post(url, {"_action": "add_line", "kind": "labour", "defect": quoted.pk, "role": role.pk, "work_type": after.pk,
               "hours": "2"})
    post(url, {"_action": "add_line", "kind": "part", "description": "Bracket", "cost": "40.00", "qty": "3"})
    labour = quote.lines.get(kind="labour")
    assert (labour.unit_price, labour.billed_hours, labour.line_total) == (Decimal("150.00"), Decimal("2.00"), Decimal("300.00"))
    assert "all time bands" in labour.rate_rule
    post(url, {"_action": "issue"})  # no client reference: refused
    quote.refresh_from_db()
    assert quote.status == "draft"
    post(url, {"_action": "header", "client_ref": "PO-18", "notes": "internal"})
    post(url, {"_action": "issue"})
    quote.refresh_from_db(); quoted.refresh_from_db(); left.refresh_from_db(); inspect.refresh_from_db()
    assert (quote.status, quoted.status, left.status, inspect.status) == ("issued", "quoted", "open", "open")
    shown = client.get(url).content.decode()
    assert "732.00" in shown and "73.20" in shown and "805.20" in shown
    report = __import__("sara.modules.reports.data", fromlist=["data"]).defects(site.pk, status="quoted")
    cols, rows = report["sections"][0]["columns"], report["sections"][0]["rows"]
    assert [(r[cols.index("Quote")], r[cols.index("Quote status")]) for r in rows] == [(quote.number, "Issued")]
    post(url, {"_action": "approve"})
    quote.refresh_from_db(); quoted.refresh_from_db()
    assert (quote.status, quoted.status) == ("approved", "approved")
    pdf = client.get(f"/quotes/{quote.pk}/pdf/")
    assert pdf["Content-Type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    assert b"internal" not in outputs.pdf(quote)
    assert not any(u.startswith("/admin/") for u in seen)


# Step 19 (stage 4c): a rate card import prices what had no rate.

def test_19_rate_card_import(world, client):
    """Stage 4c. The round's 12M link is unpriced again (its rate line and billing line removed); a fictional rate card sheet
    (service and remedial lines, one class text the system does not know, resolved once in the preview) is imported into the
    contract, and Price again bills that one link at the imported price."""
    from django.contrib.auth.models import Group
    from django.core.files.uploadedfile import SimpleUploadedFile

    from sara.modules.register_import.tests.xlsx import workbook

    rid, contract = world["round_id"], Contract.objects.get(number="DEMO-001")
    cls, f12, variant = world["unpriced_rate"]
    asset_class = Asset.objects.get(asset_ref=world["unpriced_ref"]).asset_class
    assert pricing_api.delete_rate_line(contract.pk, "service", cls, f12, variant) == 1
    BillingLine.objects.filter(round_id=rid, asset_ref=world["unpriced_ref"], frequency_code="12M").delete()
    assert [x["asset_ref"] for x in billing_api.unpriced_links(rid)] == [world["unpriced_ref"]]

    head = ["Item", "Frequency", "Kind", "Variant", "Price", "Description", "SOR"]
    rows = [head, ["Acme Unit Type Z", "12M", "", variant, "$7.50", "", ""],
            [asset_class.name, "", "remedial", variant, "210", "Replace unit", "SOR-19"],
            [asset_class.name, "6M", "", variant, "n/a", "", ""]]
    user = get_user_model().objects.create_user("s19_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    r = client.post("/reference-import/rate-card/", {"contract": contract.pk,
                                                    "file": SimpleUploadedFile("card.xlsx", workbook(rows))})
    assert r.status_code == 302
    url = r["Location"]
    post = {"columns_posted": "1", "contract": contract.pk, "sheet": "Register", "heading_row": "1", "col_asset_class": "Item",
            "col_frequency": "Frequency", "col_kind": "Kind", "col_variant": "Variant", "col_unit_price": "Price",
            "col_description": "Description", "col_sor_code": "SOR"}
    resolve = client.post(url, {**post, "action": "resolve"}).content.decode()
    assert "Acme Unit Type Z" in resolve  # the unknown class text is asked about once
    post.update(resolve_posted="1", cls_0=asset_class.pk, cls_1=asset_class.pk, cls_2=asset_class.pk,
                freq_0=f12, freq_1=Frequency.objects.get(code="6M").pk)
    preview = client.post(url, {**post, "action": "preview"}).content.decode()
    assert "not a number" in preview
    assert "2 new, 0 changed" in preview
    r = client.post(url, {**post, "action": "apply"})
    assert r.status_code == 302
    assert pricing_api.find_rate(contract, "service", cls, f12, variant) == Decimal("7.50")
    assert billing_api.price_again(rid) == 1 and billing_api.price_again(rid) == 0
    line = BillingLine.objects.get(round_id=rid, asset_ref=world["unpriced_ref"], frequency_code="12M")
    assert line.unit_price == Decimal("7.50")
    assert billing_api.unpriced_links(rid) == []


# Step 22 (stage 4c-2): a quote is filled onto the customer's own quote template.

def test_22_quote_on_customer_template(world, client, update_golden):
    """Stage 4c-2. The step 18 quote (approved, one defect: remedial 150.00 x 2, labour 2 h at 150.00, part 3 x 44.00) is
    filled onto a fictional customer quote template through the fill screen. Per defect row: SOR rate applied 300.00 (the
    remedial line total, 150.00 x 2), labour hours 2 at 150.00 an hour. The part was added to the whole quote, so the defect
    row has no material cost. The three formula columns are carried down
    and the table covers the header row and the one row; SARA does not write them."""
    from django.contrib.auth.models import Group

    from sara.modules.customer_reports.models import TemplateColumn, TemplateHeaderCell
    from sara.modules.quotes.models import Quote

    quote = Quote.objects.get()
    site = quote.site
    tpl = _upload(site.client, "S22 quote", "quote", "customer_quote_template.xlsx", "Quote", 9)
    for cell, key in (("B3", "quote_client_ref"), ("B4", "quote_issued_on"), ("B5", "contract_number"), ("B6", "site_name")):
        TemplateHeaderCell.objects.create(template=tpl, cell=cell, source_key=key)
    for letter, key, kind in (("B", "asset_ref", "text"), ("H", "description", "text"), ("N", "quote_sor_rate", "number"),
                              ("O", "quote_labour_hours", "number"), ("P", "quote_labour_rate", "number"),
                              ("Q", "quote_material_qty", "number"), ("R", "quote_material_unit_cost", "number"),
                              ("U", "quote_when", "text")):
        TemplateColumn.objects.create(template=tpl, letter=letter, source_key=key, output_type=kind)
    user = get_user_model().objects.create_user("s22_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    resp = client.post("/customer-reports/fill/", {"kind": "quote", "quote": quote.pk, "template": tpl.pk})
    assert resp.status_code == 200 and resp["Content-Type"].endswith("spreadsheetml.sheet")
    sheet = _normalised_sheet(resp.content, "Quote", last_row=10)
    cells = sheet["cells"]
    assert cells["B3"] == "PO-18" and cells["B5"] == "DEMO-001"
    assert (cells["N9"], cells["O9"], cells["P9"]) == (300, 2, 150)  # SOR rate applied is the remedial line total (150 x 2)
    assert not any(c.startswith("A") and int(c[1:]) > 8 for c in cells)  # the customer's own ID column is not ours to fill
    assert all(cells[f"{c}9"].startswith("=") for c in "VWX") and "V10" not in cells  # formulas stay, one row written
    parts, _order = _parts(resp.content)
    assert 'ref="A8:X9"' in parts["xl/tables/table1.xml"].decode()
    _golden(update_golden, "customer_quote_s22_fill.json", sheet)


# Step 23 (stage 4c-2): the customer's FM company returns the asset register with its own IDs.

def test_23_client_asset_ids_returned(world, client):
    """Stage 4c-2. The asset register export of DEMO-S1 is 'returned' with a Client asset ID added to three rows: two matched
    by barcode and one by site asset ref (the file has no Site column; the site is chosen on the screen). After the import
    the register shows the IDs, nothing else on those assets has changed, and the handover fill carries them."""
    from django.contrib.auth.models import Group
    from django.core.files.uploadedfile import SimpleUploadedFile
    from openpyxl import Workbook

    from sara.core.fields import field_for_role

    site = Site.objects.get(code="DEMO-S1")
    from sara.core.models import Field

    for role, label in (("barcode", "Barcode"), ("site_ref", "Site asset ref"), ("client_asset_id", "Client asset ID")):
        if field_for_role(role) is None:
            Field.objects.create(label=label, type="text", role=role, audience="customer")
    barcode_key, ref_key = field_for_role("barcode").key, field_for_role("site_ref").key
    id_key = field_for_role("client_asset_id").key
    assets = list(Asset.objects.filter(site=site, status="active").order_by("asset_ref")[:3])
    for n, a in enumerate(assets):
        a.values = {**{k: v for k, v in (a.values or {}).items() if k != id_key},
                    (ref_key if n == 2 else barcode_key): f"S23-{n}"}
        a.save()
    snapshot = {a.pk: (a.asset_class_id, a.location_id, a.status, {k: v for k, v in a.values.items() if k != id_key})
                for a in assets}

    user = get_user_model().objects.create_user("s23_coord", password="***")
    user.groups.add(Group.objects.get(name="Admin"))  # the internal asset ref column is for Admins (4a8 A4)
    from tests.layout_helpers import add_source
    add_source(site.client_id, "asset_ref")
    add_source(site.client_id, "client_asset_id")
    client.force_login(user)
    export = client.get(f"/reports/asset-register/?site={site.pk}&export=xlsx")
    assert export.status_code == 200
    src = load_workbook(io.BytesIO(export.content)).worksheets[0]
    heads = next(([c.value for c in row] for row in src.iter_rows(max_row=8) if "Asset ref" in [c.value for c in row]), [])
    assert "Asset ref" in heads and "Client asset ID" in heads  # the customer copy of the export carries the ID column
    out = Workbook()
    ws = out.active
    ws.title = "Register"
    ws.append(["Barcode", "Site asset ref", "Client asset ID"])
    ws.append(["S23-0", None, "FM-100"])
    ws.append(["S23-1", None, "FM-101"])
    ws.append([None, "S23-2", "FM-102"])
    ws.append(["S23-NOPE", None, "FM-103"])
    buf = io.BytesIO()
    out.save(buf)

    r = client.post("/reference-import/asset-ids/", {"client": site.client.pk, "site": site.pk,
                                                     "file": SimpleUploadedFile("returned.xlsx", buf.getvalue())})
    assert r.status_code == 302
    url = r["Location"]
    post = {"columns_posted": "1", "client": site.client.pk, "site": site.pk, "sheet": "Register", "heading_row": "1",
            "col_client_asset_id": "Client asset ID", "col_barcode": "Barcode", "col_site_ref": "Site asset ref"}
    page = client.post(url, {**post, "action": "preview"}).content.decode()
    assert "Will set" in page and "Not found" in page
    resp = client.post(url, {**post, "action": "apply"})
    assert resp.status_code == 302 and "3 set" in client.get(resp["Location"]).content.decode()
    for n, a in enumerate(assets):
        a.refresh_from_db()
        assert a.values[id_key] == f"FM-10{n}"
        before = snapshot[a.pk]
        assert (a.asset_class_id, a.location_id, a.status, {k: v for k, v in a.values.items() if k != id_key}) == before
    assert AuditEntry.objects.filter(model="core.Asset", object_id=str(assets[0].pk), action="update").exists()

    # the handover fill carries the IDs: a column mapped to the client asset ID
    from sara.modules.customer_reports.models import TemplateColumn

    rid = world["round_id"]
    tpl = _upload(site.client, "S23 handover", "round_handover", "customer_handover_template.xlsx", "Asset Data", 11)
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    TemplateColumn.objects.create(template=tpl, letter="C", source_key="client_asset_id")
    resp = client.post("/customer-reports/fill/", {"kind": "round_handover", "round": rid, "template": tpl.pk})
    assert resp.status_code == 200
    sheet = load_workbook(io.BytesIO(resp.content))["Asset Data"]
    carried = {sheet.cell(row=r, column=1).value: sheet.cell(row=r, column=3).value for r in range(11, 40)
               if sheet.cell(row=r, column=1).value}
    for n, a in enumerate(assets):
        if a.asset_ref in carried:
            assert carried[a.asset_ref] == f"FM-10{n}"
    assert any(str(v).startswith("FM-10") for v in carried.values())


def _admin(client, name):
    from django.contrib.auth.models import Group

    user = get_user_model().objects.create_user(name, password="***")
    user.groups.add(Group.objects.get(name="Admin"))
    client.force_login(user)


def _package_upload(client, blob):
    from django.core.files.uploadedfile import SimpleUploadedFile

    r = client.post("/packages/import/", {"action": "upload", "file": SimpleUploadedFile("p.sarapack", blob)})
    assert r.status_code == 302
    return r["Location"]


def test_20_definitions_package(world, client):
    """Stage 4d. An Admin exports every definitions section through the shell, uploads the file to the same install:
    everything previews as same; a changed frequency previews as a clash, is kept on a plain Import and takes the
    file's value when chosen. Nothing is deleted."""
    import zipfile

    _admin(client, "s20_admin")
    page = client.get("/packages/export/").content.decode()
    keys = re.findall(r'name="s_([a-z_]+)"', page)
    assert {"class_tree", "fields", "frequencies", "value_lists", "task_list_presets"} <= set(keys)
    resp = client.post("/packages/export/", {"name": "Scenario defs", **{f"s_{k}": "on" for k in keys}})
    assert resp.status_code == 200 and resp["Content-Disposition"].endswith('.sarapack"')
    blob = resp.content
    assert "manifest.json" in zipfile.ZipFile(io.BytesIO(blob)).namelist()
    counts = (Frequency.objects.count(), Asset.objects.count())
    url = _package_upload(client, blob)
    preview = client.get(url).content.decode()
    assert "0 clash" in preview and "Keep mine" not in preview
    freq = Frequency.objects.order_by("months").first()
    months = freq.months
    Frequency.objects.filter(pk=freq.pk).update(months=months + 200)
    url = _package_upload(client, blob)
    page = client.get(url).content.decode()
    assert "1 clash" in page
    client.post(url, {"action": "import", **{f"s_{i}": "on" for i in range(len(keys))}})
    freq.refresh_from_db()
    assert freq.months == months + 200
    url = _package_upload(client, blob)
    page = client.get(url).content.decode()
    select = re.search(r'name="(c_\d+_\d+)"', page).group(1)
    client.post(url, {"action": "import", **{f"s_{i}": "on" for i in range(len(keys))}, select: "file"})
    freq.refresh_from_db()
    assert freq.months == months
    assert (Frequency.objects.count(), Asset.objects.count()) == counts


def test_21_client_setup_package(world, client):
    """Stage 4d. The scenario client's setup is exported from the shell and imported into the same install: every
    section previews as same, Import changes nothing and the source install's customer templates keep their workbooks.
    (The second-database rebuild is the accept test in tests/test_packages_roundtrip.py; this step runs the screens.)"""
    from sara.modules.customer_reports.models import CustomerTemplate

    _admin(client, "s21_admin")
    site = Site.objects.get(code="DEMO-S1")
    code = site.client.code
    page = client.get(f"/packages/export-client/?client={code}").content.decode()
    keys = re.findall(r'name="s_([a-z_]+)"', page)
    assert {"sites", "contracts", "rate_lines", "customer_templates"} <= set(keys)
    resp = client.post("/packages/export-client/", {"client": code, **{f"s_{k}": "on" for k in keys}})
    assert resp.status_code == 200
    templates = CustomerTemplate.objects.filter(client__code=code).count()
    assets = Asset.objects.count()
    url = _package_upload(client, resp.content)
    page = client.get(url).content.decode()
    assert "0 clash" in page and "1 clash" not in page
    client.post(url, {"action": "import", **{f"s_{i}": "on" for i in range(80)}})
    assert CustomerTemplate.objects.filter(client__code=code).count() == templates
    assert Asset.objects.count() == assets
    assert Site.objects.filter(code="DEMO-S1").exists()


def test_24_backup_and_move(world, tmp_path, settings):
    """Stage 4a6. The scenario install is backed up and restored into a second, empty database (as when an install moves
    to a Windows laptop): the row counts, the scenario's reports and the stored round workbook come out the same there."""
    import hashlib
    import shutil
    import uuid

    import psycopg

    from sara.core import backup
    from sara.modules.reports import data
    from sara.modules.rounds.models import WorkbookCopy

    try:
        backup.find_tool("pg_dump")
        backup.find_tool("pg_restore")
    except backup.BackupError:
        pytest.skip("pg_dump / pg_restore are not installed here")
    rid, copy_id = world["round_id"], world["copy_id"]
    site = Site.objects.get(code="DEMO-S1")
    settings.SARA_BACKUP_DIR = tmp_path / "backups"

    def snapshot():
        stored = WorkbookCopy.objects.get(pk=copy_id).file
        with stored.open("rb") as fh:
            workbook = hashlib.sha256(fh.read()).hexdigest()
        return {
            "counts": backup.row_counts(),
            "assurance": data.assurance(rid),
            "defects": data.defects(site.pk),
            "billing": data.billing(rid),
            "register": data.asset_register(site.pk),
            "workbook": workbook,
        }

    before = snapshot()
    assert before["counts"]["core_asset"] and before["workbook"]
    path = backup.create_backup()

    cfg = connection.settings_dict
    name = f"{cfg['NAME']}_move_{uuid.uuid4().hex[:6]}"
    admin = psycopg.connect(dbname="postgres", user=cfg.get("USER") or None, password=cfg.get("PASSWORD") or None,
                            host=cfg.get("HOST") or None, port=cfg.get("PORT") or None, autocommit=True)
    admin.execute(f'CREATE DATABASE "{name}"')
    original_name, original_media = cfg["NAME"], settings.MEDIA_ROOT
    try:
        target = {**cfg, "NAME": name}
        new_media = tmp_path / "laptop" / "media"
        backup.restore_backup(path, db=target, media_root=new_media, keep_safety_in=tmp_path / "laptop" / "backups",
                              migrate=False)
        # Point the application at the restored database and media, read the same things, then point it back.
        connection.close()
        cfg["NAME"] = name
        settings.MEDIA_ROOT = new_media
        try:
            after = snapshot()
        finally:
            connection.close()
            cfg["NAME"] = original_name
            settings.MEDIA_ROOT = original_media
    finally:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()
    assert after == before


def test_25_combined_columns(world, client):
    """Stage 4a7. A fictional customer handover template gets two combined columns set up on the Combine screen, not in
    code: a location description (site / level 1 / level 2 / level 3 / level 4 joined with ' / ') and labelled work
    orders (the 3M work order with '3M: ' before it, the 6M one with '6M: ', joined with '; '). The fill writes the
    expected text for every asset row, blanks left out with no doubled separators, and the plain `work_orders` source
    fills numbers only."""
    from django.contrib.auth.models import Group

    from sara.modules.customer_reports.models import TemplateColumn

    site = Site.objects.get(code="DEMO-S1")
    rid = world["round_id"]
    user = get_user_model().objects.create_user("s25_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    tpl = _upload(site.client, "S25 handover", "round_handover", "customer_handover_template.xlsx", "Asset Data", 11)
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    TemplateColumn.objects.create(template=tpl, letter="E", source_key="work_orders")

    def part(**kw):
        return kw

    def combine(letter, parts, join):
        count = len(parts)
        data = {"count": count, "do": "save", "join_with": join, "skip_blanks": "on"}
        for i, p in enumerate(parts):
            for f in ("source", "fixed", "before", "after", "join"):
                data[f"{f}_{i}"] = p.get(f, "")
        assert client.post(f"/customer-reports/{tpl.pk}/combine/{letter}/", data).status_code == 302

    combine("C", [part(source=k) for k in ("site_name", "level1", "level2", "level3", "level4")], " / ")
    combine("D", [part(source="work_order:3M", before="3M: "), part(source="work_order:6M", before="6M: ")], "; ")
    assert TemplateColumn.objects.get(template=tpl, letter="C").parts[0] == {"source": "site_name"}

    resp = client.post("/customer-reports/fill/", {"kind": "round_handover", "round": rid, "template": tpl.pk})
    assert resp.status_code == 200
    sheet = load_workbook(io.BytesIO(resp.content))["Asset Data"]
    records = [(sheet.cell(row=r, column=1).value, sheet.cell(row=r, column=3).value,
                sheet.cell(row=r, column=4).value, sheet.cell(row=r, column=5).value) for r in range(11, 80)
               if sheet.cell(row=r, column=1).value]
    assert records
    by_ref = {a.asset_ref: a for a in Asset.objects.filter(site=site)}
    for ref, where, labelled, numbers in records:
        loc = by_ref[ref].location
        levels = [site.name] + [x for x in (loc.level1, loc.level2, loc.level3, loc.level4) if x]
        assert where == " / ".join(levels)  # blank levels are left out, no doubled separator
        assert numbers == "C-DEMO-S1-ACC-6M; C-DEMO-S1-ACC-12M"  # numbers only, joined by the default "; "
        assert labelled == "6M: C-DEMO-S1-ACC-6M"  # the asset has no 3M work order: its part and label are left out


def test_26_report_layouts(world, client):
    """Stage 4a8. Edit the scenario client's Asset Register layout on the layout screen (drop a column, relabel another,
    add a barcode column at the end), export Excel and check the columns follow it."""
    from django.contrib.auth.models import Group

    from sara.modules.customer_reports import api as cr_api

    site = Site.objects.get(code="DEMO-S1")
    user = get_user_model().objects.create_user("s26_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    layout = cr_api.report_layout(site.client_id, "asset_register")
    cols = cr_api.ordered_columns(layout)
    offered = {k for k, _, _ in cr_api.layout_sources("asset_register", admin=False)}
    kept = [c for c in cols[1:] if c.source_key in offered]  # a column whose field was retired since is dropped by hand
    post = {"count": str(len(kept) + 1), "name": layout.name, "q": f"site={site.pk}", "do": "save", "group_by": ""}
    for i, c in enumerate(kept):
        post.update({f"id_{i}": str(c.pk), f"src_{i}": c.source_key, f"head_{i}": "Where it is" if i == 0 else c.heading,
                     f"type_{i}": c.output_type, f"np_{i}": "0", f"join_{i}": c.join_with or "", f"skip_{i}": "on", f"rep_{i}": "on"})
    n = len(kept)
    post.update({f"id_{n}": "", f"src_{n}": "barcode", f"head_{n}": "Tag", f"type_{n}": "text", f"np_{n}": "0",
                 f"join_{n}": "", f"skip_{n}": "on", f"rep_{n}": "on"})
    resp = client.post(f"/customer-reports/layout/{layout.pk}/", post)
    assert resp.status_code == 302, resp.context["errors"]
    export = client.get(f"/reports/asset-register/?site={site.pk}&export=xlsx")
    sheet = load_workbook(io.BytesIO(export.content)).worksheets[0]
    headings = [c.value for c in next(r for r in sheet.iter_rows() if "Tag" in [c.value for c in r])]
    assert headings[0] == "Where it is" and headings[-1] == "Tag"
    assert len(headings) == len(kept) + 1


def test_27_asset_lookup(world, client):
    """Stage 4a8. Find a scenario asset by barcode, then by site > building > room, and check the card's location."""
    from django.contrib.auth.models import Group

    from sara.core import fields as core_fields

    site = Site.objects.get(code="DEMO-S1")
    user = get_user_model().objects.create_user("s27_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    key = core_fields.role_keys()["barcode"]
    asset = next(a for a in Asset.objects.filter(site=site).select_related("location") if (a.values or {}).get(key))
    loc = asset.location
    barcode = asset.values[key]
    page = client.get("/reports/lookup/", {"find": barcode}).content.decode()
    if page.count('id="lookup-card"') == 0:  # the scenario repeats some barcodes: pick the asset from the list
        page = client.get("/reports/lookup/", {"asset": asset.pk}).content.decode()
    assert 'id="lookup-card"' in page and loc.level1 in page
    names = [n for n in site.level_names() if n]
    want = {"site": site.pk, "level1": loc.level1}
    if loc.level2:
        want["level2"] = loc.level2
    listing = client.get("/reports/lookup/", want).content.decode()
    assert f"?asset={asset.pk}" in listing
    card = client.get("/reports/lookup/", {"asset": asset.pk}).content.decode()
    assert f"{names[0]}: {loc.level1}" in card and site.name in card


# Steps 28 and 29 (stage 4a9): capture next visit, and the defect lifecycle to a close by the next round's Pass.

def _next_round(site, label, start):
    contract = contract_for(site)
    rid = rounds_api.plan_round(site.pk, contract.pk, label, ["6M", "12M"], start, start.replace(day=28))
    (cid,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    return rid, cid


def _return_and_approve(cid, workbook, user):
    """Stage the technician's workbook, accept every exception and approve; returns (return id, review, counts)."""
    ret = returns_api.stage_return(cid, workbook, user)
    for e in returns_api.review(ret)["exceptions"]:
        if not e["resolution"]:
            returns_api.resolve(e["id"], "accept" if "accept" in e.get("actions", ("accept",)) else e["actions"][0], user)
    review = returns_api.review(ret)
    return ret, review, returns_api.approve(ret, user)


def test_28_capture_next_visit(world, client):
    """A scenario asset missing its serial (a field flagged 'Capture on site when blank') is listed on Capture next
    visit, the next round's workbook shades its Serial cell and comments it, the return fills the serial,
    the review counts it captured and the list drops it."""
    from django.contrib.auth.models import Group

    from sara.core import capture_views
    from sara.core.models import Field
    from sara.modules.rounds.workbook import CAPTURE_FILL

    site = Site.objects.get(code="DEMO-S1")
    user = get_user_model().objects.create_user("s28_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    serial = Field.objects.get(active=True, role="serial")
    was = serial.capture_on_site
    serial.capture_on_site = True
    serial.save()
    try:
        rid, cid = _next_round(site, "E2E capture 2027", date(2027, 6, 1))
        in_copy = Asset.objects.filter(pk__in=rounds_api.copy_asset_ids(cid), status="active").order_by("pk")
        asset = in_copy.first()
        asset.values = {**asset.values, serial.key: ""}
        asset.save()
        # a blank serial lists the asset on the screen
        listed = {a.pk: labels for a, labels in capture_views.needing_capture(site_id=site.pk)}
        assert "Serial" in listed[asset.pk]
        client.force_login(user)
        page = client.get("/contracts/capture-next-visit/", {"site": site.pk}).content.decode()
        assert "Capture next visit" in page and "Serial" in page
        # the round workbook names it and shades the cell
        wb = load_workbook(io.BytesIO(rounds_api.generate(cid)))
        found = False
        for ws in wb.worksheets:
            keys = {c.value: c.column for c in ws[1] if c.value}
            if serial.key not in keys:
                continue
            for r in range(3, ws.max_row + 1):
                if ws.cell(row=r, column=1).value == asset.asset_ref:
                    found = True
                    assert ws.cell(row=r, column=keys[serial.key]).comment.text == "Missing: capture on site"
                    assert ws.cell(row=r, column=keys[serial.key]).fill.start_color.rgb[-6:] == CAPTURE_FILL.start_color.rgb[-6:]
                    assert ws.protection.sheet
        assert found, "the asset is on no sheet with a Serial column"
        # the technician fills the serial and reports the asset
        sheet = next(ws.title for ws in wb.worksheets if ws.cell(row=1, column=1).value and any(
            ws.cell(row=r, column=1).value == asset.asset_ref for r in range(3, ws.max_row + 1)))
        saved = fill(rounds_api.generate(cid), [{"sheet": sheet, "ref": asset.asset_ref, "set": {
            "result": "Pass", "tech_initials": "DT1", "date_serviced": date.today(), serial.key: "S28-SER-1"}}])
        ret, review, _counts = _return_and_approve(cid, saved, user)
        assert review["summary"]["captured"] >= 1
        asset.refresh_from_db()
        assert asset.values[serial.key] == "S28-SER-1"
        assert asset.pk not in {a.pk for a, _ in capture_views.needing_capture(site_id=site.pk)}
    finally:
        serial.capture_on_site = was
        serial.save()


def test_29_defect_lifecycle(world, client):
    """A defect raised at step 3 and approved on a quote at step 18 is marked rectified from its quote, stays
    rectified, and is closed by the Pass on its asset in the next round's return (reason 'Passed on round <period>')."""
    from django.contrib.auth.models import Group

    site = Site.objects.get(code="DEMO-S1")
    defect = Defect.objects.filter(status="approved", asset__site=site).order_by("pk").first()
    assert defect is not None, "step 18 should have left an approved defect"
    user = get_user_model().objects.create_user("s29_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    from sara.modules.quotes.models import QuoteDefect

    link = QuoteDefect.objects.filter(defect=defect).first()
    quote = link.quote if link else None
    assert quote is not None
    resp = client.post(f"/quotes/{quote.pk}/", {"_action": "rectify"})
    assert resp.status_code == 302
    defect.refresh_from_db()
    assert defect.status == "rectified" and defect.rectified_on == date.today() and defect.rectified_by_id == user.pk
    assert QuoteDefect.objects.filter(defect=defect).exists()  # it keeps its quote link
    assert AuditEntry.objects.filter(model="core.Defect", object_id=str(defect.pk), after__status="rectified").exists()

    rid, cid = _next_round(site, "E2E next 2027", date(2027, 9, 1))
    data = rounds_api.generate(cid)
    wb = load_workbook(io.BytesIO(data))
    sheet = next(ws.title for ws in wb.worksheets if any(
        ws.cell(row=r, column=1).value == defect.asset.asset_ref for r in range(3, ws.max_row + 1)))
    ws = wb[sheet]
    keys = {c.value: c.column for c in ws[1] if c.value}
    row = next(r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value == defect.asset.asset_ref)
    assert f"{defect.number} rectified" in ws.cell(row=row, column=keys["open_defects"]).value  # what to check
    saved = fill(data, [{"sheet": sheet, "ref": defect.asset.asset_ref, "set": {
        "result": "Pass", "tech_initials": "DT1", "date_serviced": date.today()}}])
    _ret, review, counts = _return_and_approve(cid, saved, user)
    assert counts["defects_closed"] == 1
    defect.refresh_from_db()
    assert defect.status == "closed" and defect.closed_on == date.today()
    assert defect.closed_reason == "Passed on round E2E next 2027" and defect.closed_by_round_id == rid
    assert defect.number == f"D{defect.pk}"


def test_30_held_rows(world, client, tmp_path):
    """Stage 4a11. A second site's register has a class 'Other' under two subsystems and a misspelt make. The import
    holds the 'Other' rows; half go to one class and half to another from Outstanding; the misspelt make lands on
    the correct one (which test 11 created)."""
    from django.contrib.auth.models import Group
    from django.core.files.uploadedfile import SimpleUploadedFile
    from openpyxl import Workbook

    from sara.core.models import AssetClass, Manufacturer
    from sara.modules.register_import import importer
    from sara.modules.register_import.models import HeldRow, ImportRun

    demo_client = Site.objects.get(code="DEMO-S3").client
    site = Site.objects.create(client=demo_client, code="DEMO-S30", name="Demo Jetty", address="5 Example Street",
                               level1_name="Building", level2_name="Floor", level3_name="Area", level4_name="Room")
    class_api.copy_presets_to_site(site.pk)
    user = get_user_model().objects.create_user("s30_admin")
    user.groups.add(Group.objects.get(name="Admin"))
    client.force_login(user)

    head = ["Building", "Floor", "Area/Wing", "Room", "SubSystem", "AssetType", "Manufacturer", "Barcode"]
    data = [("Jetty", "G", "A", "R1", "CCTV", "Other", "Zentrix Securty", "J1"),
            ("Jetty", "G", "A", "R2", "CCTV", "Other", "Zentrix  Security ", "J2"),
            ("Jetty", "G", "A", "R3", "Access Control", "Other", "Zentrix Security", "J3"),
            ("Jetty", "G", "A", "R4", "Access Control", "Other", "Zentrix Security", "J4")]
    wb = Workbook()
    ws = wb.active
    ws.title = "Jetty register"
    ws.append(head)
    for r in data:
        ws.append(list(r))
    path = tmp_path / "jetty.xlsx"
    wb.save(path)
    resp = client.post("/register-import/new/", {"site": site.pk, "file": SimpleUploadedFile(path.name, path.read_bytes())})
    run_id = int(resp["Location"].strip("/").split("/")[-2])
    post = {"action": "save", "heading_row": 1, "name": "Jetty register", "gap_text": "-", "n": len(head),
            "repeated_barcodes": "refuse"}
    assign = {"Building": "level1", "Floor": "level2", "Area/Wing": "level3", "Room": "level4",
              "SubSystem": "subsystem", "AssetType": "class", "Manufacturer": "field:manufacturer",
              "Barcode": "field:barcode"}
    for i, h in enumerate(head):
        post[f"heading-{i}"], post[f"target-{i}"] = h, assign[h]
    mapped = client.post(f"/register-import/{run_id}/map/", post)
    assert mapped.status_code == 302, [str(m) for m in mapped.context["messages"]] + list(mapped.context.get("errors", []))

    # the misspelt make is an alias of the existing one; the rows of class 'Other' are held, not blocking
    run = ImportRun.objects.get(pk=run_id)
    plan = importer.plan_for(run)[1]
    assert plan.can_import and len(plan.held_rows) == 4 and not plan.importable
    zentrix = Manufacturer.objects.get(name="Zentrix Security")
    client.post(f"/register-import/{run_id}/resolve/", {
        "n_classes": 0, "n_items": 0, "n_makes": 1, "m0_key": "zentrix securty", "m0_text": "Zentrix Securty",
        "m0_alias": "on", "m0_make": zentrix.pk})  # 4a12 C3: the Is alias tick
    assert client.post(f"/register-import/{run_id}/preview/", {"action": "import"}).status_code == 302
    run.refresh_from_db()
    assert run.status == "imported" and run.counts["assets"] == 0
    assert HeldRow.objects.filter(run=run, state="held").count() == 4
    assert not Asset.objects.filter(site=site).exists()  # held rows are in no register

    camera = AssetClass.objects.get(name="Demo Fixed Camera")
    reader = AssetClass.objects.get(name="Demo Card Reader")
    for subsystem, cls in (("CCTV", camera), ("Access Control", reader)):
        page = client.get("/register-import/outstanding/", {"site": site.pk, "subsystem": subsystem})
        assert page.status_code == 200 and b"Other" in page.content
        ids = list(HeldRow.objects.filter(run=run, subsystem_text__iexact=subsystem).values_list("pk", flat=True))
        assert len(ids) == 2
        resp = client.post("/register-import/outstanding/", {
            "site": site.pk, "rows": ids, "do": "assign", "a_sub": cls.group.root.pk,
            "a_class": cls.pk})
        assert resp.status_code == 302
    assert not HeldRow.objects.filter(run=run, state="held").exists()
    assert Asset.objects.filter(site=site, asset_class=camera).count() == 2
    assert Asset.objects.filter(site=site, asset_class=reader).count() == 2
    make_key = next(f for f in Asset.objects.filter(site=site).first().values if f == "manufacturer")
    assert {a.values[make_key] for a in Asset.objects.filter(site=site)} == {"Zentrix Security"}
    assert Manufacturer.objects.filter(name__istartswith="zentrix").count() == 1
    assert client.post(f"/register-import/{run_id}/undo/").status_code in (200, 302)  # refused: rows were assigned
    assert Asset.objects.filter(site=site).count() == 4


def test_31_capture_flags(world, client):
    """Stage 4a12. Only Barcode is flagged, and 'only where the client class code requires it'. The capture list has
    just the assets of classes that require a barcode and have none; the next workbook's barcode cells carry the
    comment (and no other field's); a return fills two and they leave the list."""
    from collections import defaultdict

    from django.contrib.auth.models import Group

    from sara.core import capture_views
    from sara.core.models import CAPTURE_REQUIRED, ClientClassCode, Field

    site = Site.objects.get(code="DEMO-S1")
    user = get_user_model().objects.create_user("s31_coord", password="***")
    user.groups.add(Group.objects.get(name="Coordinator"))
    saved_flags = list(Field.objects.values_list("pk", "capture_on_site", "capture_rule"))
    saved_levels = site.capture_blank_levels
    barcode = Field.objects.get(active=True, role="barcode")
    try:
        Field.objects.update(capture_on_site=False)
        Field.objects.filter(pk=barcode.pk).update(capture_on_site=True, capture_rule=CAPTURE_REQUIRED)
        Site.objects.filter(pk=site.pk).update(capture_blank_levels=False)
        rid, cid = _next_round(site, "E2E capture flags 2027", date(2027, 8, 1))
        by_class = defaultdict(list)
        for a in Asset.objects.filter(pk__in=rounds_api.copy_asset_ids(cid), status="active").order_by("pk"):
            by_class[a.asset_class].append(a)
        needs, spare = [c for c in by_class if len(by_class[c]) >= 3][:1], [c for c in by_class if len(by_class[c]) >= 1]
        needs = needs[0]
        other = next(c for c in spare if c != needs)
        for cls, required in ((needs, True), (other, False)):
            ClientClassCode.objects.update_or_create(
                client=site.client, asset_class=cls, defaults={"code": f"S31{cls.pk}", "barcode_required": required,
                                                               "make_required": True, "serial_required": True})
        blank, kept, not_required = by_class[needs][:2], by_class[needs][2], by_class[other][0]
        for a in blank + [not_required]:
            a.values = {k: v for k, v in a.values.items() if k != barcode.key}
            a.save()
        kept.values = {**kept.values, barcode.key: "S31-KEEP"}
        kept.save()
        # the list: only the required class, only blank barcodes; other fields never list an asset
        listed = {a.pk: labels for a, labels in capture_views.needing_capture(site_id=site.pk)}
        assert {a.pk for a in blank} <= set(listed) and listed[blank[0].pk] == [barcode.label]
        assert kept.pk not in listed and not_required.pk not in listed
        assert all(labels == [barcode.label] for labels in listed.values())
        required_classes = set(ClientClassCode.objects.filter(client=site.client, barcode_required=True).values_list(
            "asset_class_id", flat=True))  # the scenario has other barcode-required classes: they list too
        assert needs.pk in required_classes and other.pk not in required_classes
        assert all(a.asset_class_id in required_classes and not a.values.get(barcode.key)
                   for a, _ in capture_views.needing_capture(site_id=site.pk))
        # the workbook: the barcode cells of the listed assets carry the comment; no other column does
        wb = load_workbook(io.BytesIO(rounds_api.generate(cid)))
        commented, wanted = set(), {a.asset_ref for a in listed_assets(listed)}
        for ws in wb.worksheets:
            keys = {c.value: c.column for c in ws[1] if c.value}
            if barcode.key not in keys:
                continue
            for r in range(3, ws.max_row + 1):
                ref = ws.cell(row=r, column=1).value
                cells = [c for c in ws[r] if c.comment is not None and c.comment.text == "Missing: capture on site"]
                if cells:
                    assert [c.column for c in cells] == [keys[barcode.key]], (ref, [c.column for c in cells])
                    commented.add(ref)
        assert commented == wanted and {a.asset_ref for a in blank} <= commented
        # a return fills two barcodes; they leave the list, the rest stay
        sheets = {}
        for ws in wb.worksheets:
            for r in range(3, ws.max_row + 1):
                if ws.cell(row=r, column=1).value in {a.asset_ref for a in blank}:
                    sheets[ws.cell(row=r, column=1).value] = ws.title
        filled = fill(rounds_api.generate(cid), [
            {"sheet": sheets[a.asset_ref], "ref": a.asset_ref, "set": {
                "result": "Pass", "tech_initials": "DT1", "date_serviced": date.today(), barcode.key: f"S31-NEW-{i}"}}
            for i, a in enumerate(blank)])
        _return_and_approve(cid, filled, user)
        after = {a.pk for a, _ in capture_views.needing_capture(site_id=site.pk)}
        assert not after & {a.pk for a in blank} and set(listed) - {a.pk for a in blank} == after
    finally:
        for pk, flag, rule in saved_flags:
            Field.objects.filter(pk=pk).update(capture_on_site=flag, capture_rule=rule)
        Site.objects.filter(pk=site.pk).update(capture_blank_levels=saved_levels)


def listed_assets(listed):
    return list(Asset.objects.filter(pk__in=listed))
