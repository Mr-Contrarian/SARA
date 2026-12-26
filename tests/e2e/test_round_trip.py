"""The end-to-end scenario (spec 13a rule 2): one fictional round, from setup to reports.

Steps run in order and share state through the module-scoped `world` fixture. The database is rebuilt
before and after so the run does not depend on, or disturb, any other test. Steps 4 to 8 are built in
later stages and stay xfail until then; a later stage replaces an xfail with real assertions and
must not change steps 1 to 3 except to add checks."""
import io
from datetime import date

import pytest
from django.core.management import call_command
from django.test import override_settings
from openpyxl import load_workbook

from sara.core.models import Asset, Contract, Frequency, Site
from sara.core.tests.helpers import rebuild_database
from sara.modules.class_library import api as class_api
from sara.modules.rounds import api as rounds_api
from sara.modules.rounds.models import ROUND_ENTRY_KEYS, WorkbookCopy
from sara.modules.rounds.workbook import row_checksum
from sara.modules.work_order_rules import api as rules_api
from sara.demo.generator import CAMERA_EXTRA_STEP, TASKS
from tests.e2e.technician import LockedCell, fill

NEW_COLUMNS = ["tech_notes", "defect_material", "defect_labour", "defect_plant"]


@pytest.fixture(scope="module")
def world(django_db_blocker, tmp_path_factory):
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
    contract = Contract.objects.get(client__code="DEMO")
    assert contract.sites.count() == 2
    camera = Asset.objects.filter(asset_class__name="Demo Fixed Camera").first().asset_class
    f12 = Frequency.objects.get(code="12M")
    for site in contract.sites.all():
        lists = class_api.list_task_lists([camera.pk], site_id=site.pk)
        assert {t["source"] for t in lists} == {"site"}, f"{site.code}: task lists were not copied to the site"
    assert class_api.get_task_list(camera.pk, f12.pk, site_id=Site.objects.get(code="DEMO-S1").pk)[-1] == CAMERA_EXTRA_STEP
    assert any(r["scope_location_ids"] for r in rules_api.list_rules(contract.pk))
    world["contract"] = contract.pk


def test_2_round(world):
    site = Site.objects.get(code="DEMO-S1")
    rid = rounds_api.plan_round(site.pk, "E2E 2027", ["6M", "12M"], date(2027, 3, 1), date(2027, 3, 31))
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
    world.update(round_id=rid, copy_id=cid, original=data)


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
        *[{"sheet": sheet, "ref": ref, "set": {"result": "Pass", **service}} for ref in c[:3]],
        {"sheet": sheet, "ref": c[3], "set": {
            "result": "Fail - defect raised", **service, "defect_description": "Bracket cracked",
            "defect_severity": severity, "defect_material": "1 x detector", "defect_labour": "1 hour",
            "defect_plant": "Ladder", "tech_notes": "Needs a longer bracket"}},
        {"sheet": sheet, "ref": c[4], "set": {"result": "Pass", "tech_initials": "AB/CD", "date_serviced": today}},
        {"sheet": sheet, "ref": c[5], "set": {"serial": "CORRECTED-001"}},
        {"sheet": sheet, "ref": c[6], "set": {"result": "Removed", **service}},
        {"sheet": sheet, "ref": c[7], "set": {"result": "Not tested - no access", **service}},
        {"sheet": sheet, "blank": 1, "set": {
            "level1": "Block A", "level2": "Ground", "level3": "Main", "asset_class": ws0.cell(row=3, column=[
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
    assert _check_untouched_rows_valid(wb, {c[5]}) == []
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
    unreported assets get no result and are listed as unreported (spec 9)."""
    pytest.xfail("not built: stage 3b-2")


def test_5_review(world):
    """Stage 3b-2. The review screen lists every proposed change from step 4 with accept and reject; a rejected serial change
    leaves the asset as it was; nothing is written to the asset register before approval (spec 9)."""
    pytest.xfail("not built: stage 3b-2")


def test_6_approve(world):
    """Stage 3b-2. Approving writes the accepted changes to the register with one audit entry each, links results to the
    return, creates the new asset with the next asset ref, and refuses a second approval of the same return (spec 9, data-model 9)."""
    pytest.xfail("not built: stage 3b-2")


def test_7_billing(world):
    """Stage 4. The round's serviced assets price from the contract rate lines per class, frequency and variant; each rule bills
    by its billing mode (per asset or fixed per round); under `each` an asset serviced at two frequencies bills both;
    the defect's estimate feeds a remedial quote line (spec 10, data-model 9)."""
    pytest.xfail("not built: stage 4")


def test_8_reports(world):
    """Stage 4. The service report lists results per subsystem with the unreported assets; the defect report shows severity,
    material, labour and plant but never the tech notes; the customer reports show customer-audience fields only (spec 10)."""
    pytest.xfail("not built: stage 4")
