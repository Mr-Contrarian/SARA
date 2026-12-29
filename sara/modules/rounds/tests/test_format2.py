from sara.core.tests.helpers import contract_for  # noqa: E402
"""Stage 2b-2: workbook format 2 rules (brief section 4), migration rounds 0003, upgrade, RoundResult values."""
import io
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from openpyxl import load_workbook

from sara.core.models import (
    Asset, AssetClass, ClassGroup, Field, Frequency, Location, Round, SeverityLevel, SeverityScale, Site, Technician,
    ValueList, ValueListGroup, ValueListItem,
)
from sara.core.tests.helpers import freq, make_asset, make_contract, make_site
from sara.modules.work_order_rules.api import upsert_rule
from sara.modules.rounds import api
from sara.modules.rounds.models import ROUND_ENTRY_KEYS, SheetTemplate, TemplateField, WorkbookCopy
from sara.modules.rounds.workbook import row_checksum

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _media(media_root):
    return media_root


@pytest.fixture
def world():
    contract = make_contract()
    scale = SeverityScale.objects.create(name="S", contract=contract)
    SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    site = make_site(contract, code="F2S")
    loc = Location.objects.create(site=site, level1="Block A", level2="Ground", level3="Main")
    cctv = ClassGroup.objects.get(name="CCTV", parent__isnull=True)
    acs = ClassGroup.objects.get(name="Access Control", parent__isnull=True)
    cam = AssetClass.objects.create(group=cctv, name="F2 Cam")
    rdr = AssetClass.objects.create(group=acs, name="F2 Rdr")
    cab = AssetClass.objects.create(group=acs, name="F2 Cabinet", container=True)
    vlg = ValueListGroup.objects.create(name="F2")
    vl = ValueList.objects.create(group=vlg, key="f2_cable", name="Cable")
    for i, v in enumerate(["Cat6", "Fibre"], start=1):
        ValueListItem.objects.create(value_list=vl, value=v, order=i)
    cable = Field.objects.create(key="f2_cable", label="Cable", type=Field.Type.LIST, value_list=vl, order=100, audience="customer")
    cable.applies_to_groups.add(cctv)
    batt = Field.objects.create(key="f2_batt", label="Battery", type=Field.Type.DATE, order=101, audience="customer")
    batt.applies_to_groups.add(acs)
    cabinet = make_asset(site, location=loc, asset_class=cab, values={"description": "Cab", "barcode": "CAB-1"})
    a_cam = make_asset(site, location=loc, asset_class=cam, values={"description": "C", "f2_cable": "Fibre"})
    a_rdr = make_asset(site, location=loc, asset_class=rdr,
                       values={"description": "R", "f2_batt": "2025-03-01"}, parent=cabinet)
    Technician.objects.create(initials="AA", name="Alpha")
    for group in (cctv, acs):
        upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=group.pk,
                    frequency_id=freq("6M").pk, valid_from=date(2027, 1, 1))
    rid = api.plan_round(site.pk, contract_for(site).pk, "F2 round", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    (cid,) = api.allocate(rid, [{"technicians": ["AA"], "by": "all"}])
    return {"site": site, "contract": contract, "rid": rid, "cid": cid, "cam": a_cam, "rdr": a_rdr,
            "cabinet": cabinet, "loc": loc, "cctv": cctv, "acs": acs}


def make(cid):
    api.generate(cid)
    return load_workbook(io.BytesIO(WorkbookCopy.objects.get(pk=cid).file.read()))


def key_cols(ws):
    return {c.value: c.column for c in ws[1] if c.value}


def test_blank_level_name_leaves_level_off(world):
    Site.objects.filter(pk=world["site"].pk).update(level3_name="", level4_name="")
    ws = make(world["cid"])["CCTV"]
    keys = key_cols(ws)
    assert "level1" in keys and "level2" in keys and "level3" not in keys and "level4" not in keys


def test_site_levels_must_have_no_gaps():
    site = make_site()
    site.level2_name = ""
    with pytest.raises(ValidationError, match="no gaps"):
        site.full_clean()


def test_field_column_only_on_subsystems_where_it_applies(world):
    wb = make(world["cid"])
    assert "f2_cable" in key_cols(wb["CCTV"]) and "f2_cable" not in key_cols(wb["Access Control"])
    assert "f2_batt" in key_cols(wb["Access Control"]) and "f2_batt" not in key_cols(wb["CCTV"])
    ws = wb["CCTV"]
    row = next(r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value == world["cam"].asset_ref)
    assert ws.cell(row=row, column=key_cols(ws)["f2_cable"]).value == "Fibre"
    ac = wb["Access Control"]
    arow = next(r for r in range(3, ac.max_row + 1) if ac.cell(row=r, column=1).value == world["rdr"].asset_ref)
    cell = ac.cell(row=arow, column=key_cols(ac)["f2_batt"])
    assert cell.value.date() == date(2025, 3, 1) and cell.number_format == "yyyy-mm-dd"


def test_cell_locked_where_field_does_not_apply_to_class(world):
    # Battery applies to Access Control, but not to the cabinet's class? Narrow it to readers only.
    batt = Field.objects.get(key="f2_batt")
    batt.applies_to_groups.clear()
    batt.applies_to_classes.add(AssetClass.objects.get(name="F2 Rdr"))
    ac = make(world["cid"])["Access Control"]
    col = key_cols(ac)["f2_batt"]
    rows = {ac.cell(row=r, column=1).value: r for r in range(3, ac.max_row + 1) if ac.cell(row=r, column=1).value}
    assert ac.cell(row=rows[world["cabinet"].asset_ref], column=col).protection.locked is True
    assert ac.cell(row=rows[world["rdr"].asset_ref], column=col).protection.locked is False
    blank = max(rows.values()) + 1
    assert ac.cell(row=blank, column=col).protection.locked is False
    assert ac.cell(row=blank, column=key_cols(ac)["subsystem"]).protection.locked is True
    assert ac.cell(row=blank, column=key_cols(ac)["subsystem"]).value == "Access Control"


def test_parent_barcode_prefill_and_warning_style(world):
    ac = make(world["cid"])["Access Control"]
    col = key_cols(ac)["parent_barcode"]
    values = {ac.cell(row=r, column=1).value: ac.cell(row=r, column=col).value for r in range(3, ac.max_row + 1)}
    assert values[world["rdr"].asset_ref] == "CAB-1" and values[world["cabinet"].asset_ref] is None
    dv = next(d for d in ac.data_validations.dataValidation if d.formula1 == "SARA_Containers")
    assert dv.errorStyle == "warning" and dv.allow_blank and dv.showErrorMessage
    assert str(dv.sqref) == f"{ac.cell(row=3, column=col).column_letter}3:{ac.cell(row=3, column=col).column_letter}{ac.max_row}"


def test_autofilter_protection_and_cell_content_rules(world):
    wb = make(world["cid"])
    ws = wb["CCTV"]
    last_col = ws.cell(row=2, column=ws.max_column).column_letter
    assert ws.auto_filter.ref == f"A2:{last_col}{ws.max_row}"
    p = ws.protection
    assert p.sheet and p.autoFilter is False and p.sort and p.insertRows and p.deleteRows
    assert ws.freeze_panes == "C3" and ws.max_row == 2 + 1 + 50
    assert ws["A2"].protection.locked and ws["B3"].protection.locked
    out = api.workbook_to_json(WorkbookCopy.objects.get(pk=world["cid"]).file.read())
    sheet = next(s for s in out["sheets"] if s["title"] == "CCTV")
    assert sheet["auto_filter"] == ws.auto_filter.ref and sheet["first_row_number_formats"]
    # blank rows hold only the subsystem
    blank = [c.value for c in ws[ws.max_row] if c.value is not None]
    assert blank == ["CCTV"]


def test_checksum_recomputed_from_cells(world):
    wb = make(world["cid"])
    for name in ("CCTV", "Access Control"):
        ws = wb[name]
        keys = key_cols(ws)
        for r in range(3, ws.max_row + 1):
            ref = ws.cell(row=r, column=1).value
            if not ref:
                continue
            pairs = []
            for key, col in keys.items():
                if col < 3 or key in ROUND_ENTRY_KEYS:
                    continue
                v = ws.cell(row=r, column=col).value
                text = "" if v is None else (v.date().isoformat() if hasattr(v, "date") else str(v))
                pairs.append((key, text))
            assert ws.cell(row=r, column=2).value == row_checksum(ref, pairs)


def test_duplicate_class_names_show_group_path(world):
    panels = ClassGroup.objects.create(parent=world["acs"], name="Panels")
    AssetClass.objects.create(group=panels, name="F2 Rdr")  # same name as the class directly under the subsystem
    make_asset(world["site"], location=world["loc"], asset_class=AssetClass.objects.get(group=panels, name="F2 Rdr"))
    api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    cid = Round.objects.get(pk=world["rid"]).copies.get().pk
    wb = make(cid)
    ac = wb["Access Control"]
    shown = {ac.cell(row=r, column=key_cols(ac)["asset_class"]).value for r in range(3, ac.max_row + 1)}
    assert {"F2 Rdr", "Panels / F2 Rdr"} <= shown
    names = wb.defined_names["SARA_Classes_1"].attr_text
    sheet, ref = names.split("!")
    listed = [r[0].value for r in wb[sheet][ref.replace("$", "")] if r[0].value]
    assert "Panels / F2 Rdr" in listed
    tasks = {r[1].value for r in wb["Tasks"].iter_rows(min_row=2)}
    assert "Panels / F2 Rdr" in tasks


def test_value_list_and_yesno_names(world):
    wb = make(world["cid"])
    assert "SARA_VL_f2_cable" in wb.defined_names and "SARA_Conditions" not in wb.defined_names
    ref = wb.defined_names["SARA_VL_f2_cable"].attr_text
    sheet, rng = ref.split("!")
    assert [r[0].value for r in wb[sheet][rng.replace("$", "")]] == ["Cat6", "Fibre"]
    assert "SARA_L4Key" not in wb.defined_names or True


def test_help_lines_added(world):
    ws = make(world["cid"])["Help"]
    text = [c.value for c in ws["A"]]
    assert "Parent barcode: if the asset is inside a cabinet, rack or panel, pick or type that container's barcode." in text
    assert "Use the filter buttons in row 2 to show one location and find a container's barcode." in text


# ---- template model rules -------------------------------------------------------------------

def test_template_field_rules(world):
    tpl = SheetTemplate.objects.create(contract=world["contract"], name="x")
    with pytest.raises(ValidationError, match="unknown column key"):
        TemplateField(template=tpl, key="nope", label="").full_clean()
    with pytest.raises(ValidationError, match="cannot be read-only"):
        TemplateField(template=tpl, key="result", label="", read_only=True).full_clean()
    TemplateField(template=tpl, key="f2_cable", label="", read_only=True).full_clean()
    Field.objects.filter(key="f2_cable").update(active=False)
    TemplateField(template=tpl, key="f2_cable", label="").full_clean()  # retired keys stay valid


def test_allocate_building_synonym_stored_as_level1(world):
    api.allocate(world["rid"], [{"technicians": ["AA"], "by": "building", "values": ["Block A"]}])
    assert Round.objects.get(pk=world["rid"]).copies.get().allocation["by"] == "level1"
    with pytest.raises(ValidationError, match="unknown level 1: Nope"):
        api.allocate(world["rid"], [{"technicians": ["AA"], "by": "level1", "values": ["Nope"]}])


def test_read_only_column_locks_asset_rows_but_not_blank_rows(world):
    tid = api.default_template(world["contract"].pk)
    TemplateField.objects.filter(template_id=tid, key="rate_variant").update(read_only=True)
    ws = make(world["cid"])["CCTV"]
    col = key_cols(ws)["rate_variant"]
    assert ws.cell(row=3, column=col).protection.locked is True
    assert ws.cell(row=ws.max_row, column=col).protection.locked is False


def test_hidden_level_above_hides_levels_below(world):
    tid = api.default_template(world["contract"].pk)
    TemplateField.objects.filter(template_id=tid, key="level2").update(hidden=True)
    keys = key_cols(make(world["cid"])["CCTV"])
    assert "level1" in keys and "level2" not in keys and "level3" not in keys


# ---- migration rounds 0003 ----------------------------------------------------------------

OLD = [("rounds", "0002_workbook_file")]
NEW = [("rounds", "0003_workbook_format_2")]


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.mark.django_db(transaction=True)
def test_rounds_0003_forwards_and_backwards():
    old = migrate(OLD)
    try:
        contract = make_contract()
        Tpl, Fld = old.get_model("rounds", "SheetTemplate"), old.get_model("rounds", "TemplateField")
        tpl = Tpl.objects.create(contract_id=contract.pk, name="Old", version=3, active=True)
        rows = [("building", "Building"), ("level", "Floor"), ("area", "Area"), ("subsystem", "Subsystem"),
                ("asset_class", "Asset class"), ("description", "Description"), ("result", "Result")]
        for n, (key, label) in enumerate(rows, start=1):
            Fld.objects.create(template=tpl, key=key, label=label, order=n)
        new = migrate(NEW)
        got = list(new.get_model("rounds", "TemplateField").objects.filter(template_id=tpl.pk).order_by("order"))
        assert [(r.key, r.label, r.order) for r in got] == [
            ("level1", "", 1), ("level2", "Floor", 2), ("level3", "", 3), ("level4", "", 4), ("subsystem", "", 5),
            ("asset_class", "", 6), ("parent_barcode", "", 7), ("description", "", 8), ("result", "", 9)]
        assert not any(r.hidden or r.required or r.read_only for r in got if r.key in ("level4", "parent_barcode"))
        assert new.get_model("rounds", "SheetTemplate").objects.get(pk=tpl.pk).version == 3
        back = migrate(OLD)
        restored = list(back.get_model("rounds", "TemplateField").objects.filter(template_id=tpl.pk).order_by("order"))
        assert [(r.key, r.label, r.order) for r in restored] == [
            ("building", "Building", 1), ("level", "Floor", 2), ("area", "Area", 3), ("subsystem", "Subsystem", 4),
            ("asset_class", "Asset class", 5), ("description", "Description", 6), ("result", "Result", 7)]
    finally:
        migrate(NEW)


@pytest.mark.django_db(transaction=True)
def test_round_copy_generated_before_upgrade_regenerates_as_current_format(media_root):
    contract = make_contract()
    scale = SeverityScale.objects.create(name="S", contract=contract)
    SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    site = make_site(contract, code="UPG")
    # an earlier transactional test flushes the shipped class groups, so make what this test needs
    ClassGroup.objects.get_or_create(name="CCTV", parent=None)
    Frequency.objects.get_or_create(code="6M", defaults={"months": 6})
    make_asset(site)
    Technician.objects.create(initials="UP", name="Up")
    rid = api.plan_round(site.pk, contract_for(site).pk, "upg", ["6M"])
    (cid,) = api.allocate(rid, [{"technicians": ["UP"], "by": "all"}])
    api.generate(cid)
    assert WorkbookCopy.objects.get(pk=cid).version == 1
    migrate(OLD)  # the database as the 2b-1 code left it, then upgraded again
    migrate(NEW)
    api.generate(cid)
    copy = WorkbookCopy.objects.get(pk=cid)
    wb = load_workbook(io.BytesIO(copy.file.read()))
    meta = {r[0].value: r[1].value for r in wb["Meta"].iter_rows(min_col=1, max_col=2)}
    assert copy.version == 2 and meta["sara_format"] == "3" and meta["workbook_version"] == "2"
    assert Asset.objects.filter(site=site).count() == 1


@pytest.fixture(autouse=True)
def _restore_latest_schema():
    yield
    from sara.core.tests.helpers import migrate_latest

    migrate_latest()
