"""Stage 2: planning, allocation, generation, workbook content, normaliser, screens, commands."""
import io
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from openpyxl import load_workbook

from sara.core.models import (
    Asset, AssetClass, Location, Manufacturer, Round, SeverityLevel, SeverityScale, Site, ClassGroup, Technician,
)
from sara.core.tests.helpers import freq, make_asset, make_contract, make_site, contract_for
from sara.modules.class_library import api as class_api
from sara.modules.rounds import api
from sara.modules.work_order_rules.api import upsert_rule
from sara.modules.rounds.models import SheetTemplate, TemplateField, WorkbookCopy

pytestmark = pytest.mark.django_db


def severity(contract):
    scale = SeverityScale.objects.create(name="S", contract=contract)
    for i, n in enumerate(["Minor", "Major", "Critical"], start=1):
        SeverityLevel.objects.create(scale=scale, rank=i, name=n)
    return scale


@pytest.fixture
def world():
    """A site with 4 assets: two buildings, two subsystems, two technicians, a severity scale."""
    contract = make_contract()
    severity(contract)
    site = make_site(contract, code="SX1")
    ba = Location.objects.create(site=site, level1="Block A", level2="Ground", level3="Main")
    bb = Location.objects.create(site=site, level1="Block B", level2="L1", level3="East")
    cctv = AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="CCTV"), name="Cam")[0]
    acs = AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="Access Control"), name="Rdr")[0]
    Manufacturer.objects.create(name="Acme")
    a1 = make_asset(site, location=ba, asset_class=cctv, values={"description": "=1+1", "manufacturer": "Acme"})
    a2 = make_asset(site, location=ba, asset_class=acs)
    a3 = make_asset(site, location=bb, asset_class=cctv)
    a4 = make_asset(site, location=bb, asset_class=acs)
    Technician.objects.create(initials="AA", name="Alpha")
    Technician.objects.create(initials="BB", name="Bravo")
    class_api.set_task_list(cctv.pk, freq("6M").pk, ["Check lens", "Check mount"])
    for group in ("CCTV", "Access Control"):
        for code in ("6M", "12M"):
            upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=ClassGroup.objects.get(name=group).pk,
                        frequency_id=freq(code).pk, valid_from=date(2027, 1, 1))
    rid = api.plan_round(site.pk, contract_for(site).pk, "2027 H1/x", ["6M", "12M"], date(2027, 3, 1), date(2027, 3, 31))
    return {"site": site, "contract": contract, "rid": rid, "assets": [a1, a2, a3, a4], "cctv": cctv}


@pytest.fixture(autouse=True)
def _media(media_root):
    return media_root


def _media_path():
    from django.conf import settings

    return settings.MEDIA_ROOT


def two_copies(rid):
    return api.allocate(rid, [
        {"technicians": ["AA"], "by": "level1", "values": ["Block A"]},
        {"technicians": ["BB"], "by": "level1", "values": ["Block B"]},
    ])


# ---- default template and planning ------------------------------------------------------

def test_default_template_created_once_with_all_keys(world):
    tid = api.default_template(world["contract"].pk)
    assert api.default_template(world["contract"].pk) == tid
    tpl = SheetTemplate.objects.get(pk=tid)
    assert tpl.active and tpl.version == 1 and tpl.name == "Default"
    from sara.modules.rounds.models import CORE_KEYS

    fields = api.column_keys()[len(CORE_KEYS):]
    assert [f.key for f in tpl.fields.order_by("order")] == CORE_KEYS[:7] + fields + CORE_KEYS[7:]
    assert all(f.label == "" and f.read_only == (f.key in ("client_asset_id", "to_capture", "open_defects"))
               for f in tpl.fields.all())
    required = {f.key for f in tpl.fields.filter(required=True)}
    assert required == {"result", "tech_initials", "date_serviced"}


def test_plan_round_rejects_unknown_frequency_and_bad_dates(world):
    with pytest.raises(ValidationError, match="unknown frequency: 99X"):
        api.plan_round(world["site"].pk, contract_for(world["site"]).pk, "p", ["6M", "99X"])
    with pytest.raises(ValidationError, match="Planned end is before"):
        api.plan_round(world["site"].pk, contract_for(world["site"]).pk, "p", ["6M"], date(2027, 2, 2), date(2027, 2, 1))
    assert Round.objects.filter(period_label="p").count() == 0


# ---- allocate ---------------------------------------------------------------------------

def test_allocate_by_building_partitions_assets(world):
    ids = two_copies(world["rid"])
    assert len(ids) == 2
    counts = [WorkbookCopy.objects.get(pk=i).copy_assets.count() for i in ids]
    assert counts == [2, 2]


def test_allocate_all_assets_one_copy(world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA", "BB"], "by": "all"}])
    copy = WorkbookCopy.objects.get(pk=cid)
    assert copy.copy_assets.count() == 4 and copy.technicians.count() == 2


def test_allocate_by_subsystem_and_asset_refs(world):
    refs = [a.asset_ref for a in world["assets"]]
    api.allocate(world["rid"], [
        {"technicians": ["AA"], "by": "subsystem", "values": ["CCTV"]},
        {"technicians": ["BB"], "by": "assets", "values": [refs[1], refs[3]]},
    ])
    assert Round.objects.get(pk=world["rid"]).copies.count() == 2


def test_allocate_reports_gaps(world):
    with pytest.raises(ValidationError) as e:
        api.allocate(world["rid"], [{"technicians": ["AA"], "by": "level1", "values": ["Block A"]}])
    assert "Assets not in any copy: " in e.value.messages[0]
    assert world["assets"][2].asset_ref in e.value.messages[0]
    assert not WorkbookCopy.objects.filter(round_id=world["rid"]).exists()


def test_allocate_reports_overlaps(world):
    with pytest.raises(ValidationError) as e:
        api.allocate(world["rid"], [
            {"technicians": ["AA"], "by": "all"},
            {"technicians": ["BB"], "by": "level1", "values": ["Block A"]},
        ])
    assert "Assets in more than one copy: " in " ".join(e.value.messages)


def test_allocate_reports_unknown_names(world):
    with pytest.raises(ValidationError) as e:
        api.allocate(world["rid"], [
            {"technicians": ["ZZ"], "by": "level1", "values": ["Nope"]},
            {"technicians": [], "by": "subsystem", "values": ["Nope2"]},
            {"technicians": [], "by": "assets", "values": ["A999999"]},
            {"technicians": [], "by": "weird"},
        ])
    text = " | ".join(e.value.messages)
    for expected in ("unknown technician: ZZ", "unknown level 1: Nope", "unknown subsystem: Nope2",
                     "unknown asset ref: A999999", "unknown by: weird"):
        assert expected in text


def test_allocate_ignores_inactive_assets(world):
    Asset.objects.filter(pk=world["assets"][3].pk).update(status=Asset.Status.REMOVED)
    ids = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    assert WorkbookCopy.objects.get(pk=ids[0]).copy_assets.count() == 3


def test_allocate_replaces_previous_and_refuses_after_issue(world):
    two_copies(world["rid"])
    api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    assert Round.objects.get(pk=world["rid"]).copies.count() == 1
    api.generate(Round.objects.get(pk=world["rid"]).copies.get().pk)
    with pytest.raises(ValidationError, match="already issued"):
        api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])


# ---- generate ---------------------------------------------------------------------------

def test_generate_stores_file_and_bumps_version(world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    data = api.generate(cid)
    copy = WorkbookCopy.objects.get(pk=cid)
    assert copy.version == 1 and copy.status == "issued" and len(copy.checksum) == 64
    assert copy.file.name.endswith(f"SX1_{world['contract'].number}_2027-H1-x_copy1_v1.xlsx")
    assert copy.file.read() == data
    assert Round.objects.get(pk=world["rid"]).status == "issued"
    api.generate(cid)
    copy.refresh_from_db()
    assert copy.version == 2 and copy.file.name.endswith("_v2.xlsx")


def test_generate_refuses_void_imported_and_missing_severity(world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    for status, text in (("imported", "Copy is imported"), ("void", "Copy is void")):
        WorkbookCopy.objects.filter(pk=cid).update(status=status)
        with pytest.raises(ValidationError, match=text):
            api.generate(cid)
    WorkbookCopy.objects.filter(pk=cid).update(status="issued")
    world["contract"].severity_scale.delete()
    with pytest.raises(ValidationError, match="no severity scale"):
        api.generate(cid)


def test_generate_refuses_template_missing_locked_key(world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    tpl = SheetTemplate.objects.create(contract=world["contract"], name="t", active=True)
    TemplateField.objects.create(template=tpl, key="level1", label="B")
    with pytest.raises(ValidationError, match="'result' cannot be hidden"):
        api.generate(cid)


def read(cid):
    return load_workbook(io.BytesIO(WorkbookCopy.objects.get(pk=cid).file.read()))


def test_workbook_structure_and_contents(world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    api.generate(cid)
    wb = read(cid)
    assert wb.sheetnames == ["Access Control", "CCTV", "Tasks", "Help", "Lists", "Meta"]
    assert wb["Lists"].sheet_state == "veryHidden" and wb["Meta"].sheet_state == "veryHidden"
    meta = {r[0].value: r[1].value for r in wb["Meta"].iter_rows(min_col=1, max_col=2)}
    assert meta["sara_format"] == "3" and meta["site_code"] == "SX1" and meta["technicians"] == "AA"
    assert meta["frequencies"] == "6M,12M" and meta["copy_number"] == "1" and meta["workbook_version"] == "1"
    ws = wb["CCTV"]
    assert ws.row_dimensions[1].hidden and ws.column_dimensions["A"].hidden
    assert ws["A1"].value == "asset_ref" and ws["B1"].value == "row_checksum"
    assert ws["A3"].value.startswith("A") and len(ws["B3"].value) == 16
    assert ws.protection.sheet and ws.freeze_panes == "C3"
    # text starting with '=' stays text, never a formula
    values = {c.value for row in ws.iter_rows() for c in row}
    assert "=1+1" in values
    cell = next(c for row in ws.iter_rows() for c in row if c.value == "=1+1")
    assert cell.data_type == "s"
    assert wb.security.lockStructure
    # 50 blank rows with the subsystem filled in
    sub_col = next(c.column for c in ws[1] if c.value == "subsystem")
    assert ws.cell(row=3 + 2 + 49, column=sub_col).value == "CCTV"
    assert ws.max_row == 2 + 2 + 50


def test_workbook_tasks_sheet_and_missing_task_list(world):
    contract = world["contract"]
    contract.multi_frequency_rule = contract.MultiFrequencyRule.EACH
    contract.save()
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    api.generate(cid)
    rows = [[c.value for c in r] for r in read(cid)["Tasks"].iter_rows(min_row=2)]
    assert ["CCTV", "Cam", "6M", 1, "Check lens"] in rows and ["CCTV", "Cam", "6M", 2, "Check mount"] in rows
    assert ["Access Control", "Rdr", "12M", None, "No task list set up - ask the coordinator"] in rows


def test_workbook_supersede_rule_uses_longest_frequency(world):
    contract = world["contract"]
    contract.multi_frequency_rule = contract.MultiFrequencyRule.SUPERSEDE
    contract.save()
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    api.generate(cid)
    freqs = {r[2].value for r in read(cid)["Tasks"].iter_rows(min_row=2)}
    assert freqs == {"12M"}


def test_workbook_validations_and_lists(world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    api.generate(cid)
    wb = read(cid)
    ws = wb["CCTV"]
    dvs = {str(dv.sqref).split(":")[0][0]: dv for dv in ws.data_validations.dataValidation}
    formulas = {dv.formula1 for dv in ws.data_validations.dataValidation}
    assert {"SARA_L1", "SARA_Results", "SARA_Severities", "SARA_Technicians", "SARA_Containers"} <= formulas
    parent = next(dv for dv in ws.data_validations.dataValidation if dv.formula1 == "SARA_Containers")
    assert parent.errorStyle == "warning"
    tech = next(dv for dv in ws.data_validations.dataValidation if dv.formula1 == "SARA_Technicians")
    assert tech.errorStyle == "warning"  # AB/CD for two technicians
    levels = [dv for dv in ws.data_validations.dataValidation
              if dv.formula1 == "SARA_L1" or any(f"SARA_L{k}Val" in dv.formula1 for k in (2, 3, 4))]
    assert len(levels) >= 3
    for dv in levels:  # stage 3b-3 brief 1.1: a location found on site warns, never refuses
        assert dv.errorStyle == "warning" and dv.showErrorMessage
        assert dv.errorTitle == "New location"
        assert dv.error == ("This location is not in SARA yet. Choose Yes to keep it; "
                            "the coordinator confirms new locations on import.")
    make = [dv for dv in ws.data_validations.dataValidation if dv.formula1 == "SARA_Manufacturers"]
    assert make and all(dv.errorStyle == "warning" and dv.showErrorMessage for dv in make)  # any typed make (4b-2)
    assert all(dv.showErrorMessage and dv.errorStyle == "stop"
               for dv in ws.data_validations.dataValidation if dv not in (parent, tech, *levels, *make))
    help_lines = [r[0].value for r in wb["Help"].iter_rows()]
    at = help_lines.index("asset class and what you know about the asset, then set Result to New asset.")
    assert help_lines[at + 1] == ("A location not in the list: type it in and choose Yes. "
                                  "Your coordinator confirms it when the workbook comes back.")
    # filter over the header row and every data row; first data row is formatted as a date
    keys = {c.value: c.column_letter for c in ws[1] if c.value}
    last = ws.max_row
    assert ws.auto_filter.ref == f"A2:{ws.cell(row=2, column=ws.max_column).column_letter}{last}"
    assert ws.protection.autoFilter is False and ws.protection.sort and ws.protection.insertRows
    assert ws[f"{keys['date_serviced']}3"].number_format == "yyyy-mm-dd"
    assert "parent_barcode" in keys and "level1" in keys
    assert "SARA_Results" in wb.defined_names
    ref = wb.defined_names["SARA_Results"].attr_text
    cells = wb["Lists"][ref.split("!")[1].replace("$", "")]
    assert [row[0].value for row in cells] == [
        "Pass", "Fail - defect raised", "Not tested - no access", "Not tested - other", "Removed", "New asset"]


def test_workbook_hidden_template_field_is_omitted(world):
    tid = api.default_template(world["contract"].pk)
    TemplateField.objects.filter(template_id=tid, key="notes").update(hidden=True)
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    api.generate(cid)
    keys = [c.value for c in read(cid)["CCTV"][1]]
    assert "notes" not in keys and "result" in keys


def test_empty_subsystem_sheet_when_allocated_by_subsystem(world):
    api.allocate(world["rid"], [
        {"technicians": ["AA"], "by": "subsystem", "values": ["CCTV", "Access Control"]},
    ])
    cid = Round.objects.get(pk=world["rid"]).copies.get().pk
    api.generate(cid)
    assert {"CCTV", "Access Control"} <= set(read(cid).sheetnames)


# ---- normaliser -------------------------------------------------------------------------

def test_normaliser_tokens_and_errors(world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    data = api.generate(cid)
    out = api.workbook_to_json(data)
    text = str(out)
    assert "'@round'" in text and "'@1'" in text and "'#'" in text
    assert "generated_at" not in out["meta"] and "checksum" not in out["meta"]
    assert out["workbook_protection"]["lock_structure"] is True
    with pytest.raises(ValidationError, match="Not a readable workbook"):
        api.workbook_to_json(b"garbage")
    wb = load_workbook(io.BytesIO(data))
    del wb["Meta"]
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ValidationError, match="no Meta sheet"):
        api.workbook_to_json(buf.getvalue())


def test_normaliser_is_independent_of_database_ids(world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    first = api.workbook_to_json(api.generate(cid))
    again = api.workbook_to_json(api.generate(cid))
    assert again["meta"].pop("workbook_version") == "2" and first["meta"].pop("workbook_version") == "1"
    assert first == again


# ---- screens ----------------------------------------------------------------------------

@pytest.fixture
def client(client):
    from django.contrib.auth.models import Group

    user = get_user_model().objects.create_user("u", password="pw-for-tests-1")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    return client


def test_screens_require_login(world, django_user_model):
    from django.test import Client

    for url in ("/rounds/", f"/rounds/{world['rid']}/", f"/rounds/{world['rid']}/allocate/"):
        r = Client().get(url)
        assert r.status_code == 302 and "/accounts/login/" in r["Location"]


def test_round_list_and_detail(client, world):
    r = client.get("/rounds/")
    assert r.status_code == 200 and b"2027 H1/x" in r.content
    assert b"data-help-key" not in r.content  # Help Mode is off by default
    from sara.core.models import UserProfile

    UserProfile.objects.update_or_create(user=get_user_model().objects.get(username="u"), defaults={"help_mode": True})
    assert b'data-help-key="round-generator.overview"' in client.get("/rounds/").content
    two_copies(world["rid"])
    body = client.get(f"/rounds/{world['rid']}/").content.decode()
    assert "not generated" in body and "AA" in body and "BB" in body and "6M, 12M" in body
    for key in ("round-generator.overview", "round-generator.copies", "round-generator.allocating-assets", "getting-around.record-screens"):
        assert f'data-help-key="{key}"' in body


def test_allocate_screen_saves_and_shows_errors(client, world):
    url = f"/rounds/{world['rid']}/allocate/"
    assert client.get(url + "?copies=2").content.count(b"data-copy=") == 2
    assert client.get(url + "?copies=zzz").content.count(b"data-copy=") == 1
    bad = client.post(url, {"copies": "1", "copy-1-technicians": "AA", "copy-1-by": "level1", "copy-1-values": "Block A"})
    assert bad.status_code == 200 and b"Assets not in any copy" in bad.content
    assert client.post(url, {"copies": "x"}).content.count(b"whole number") == 1
    ok = client.post(url, {
        "copies": "2",
        "copy-1-technicians": "AA", "copy-1-by": "level1", "copy-1-values": "Block A",
        "copy-2-technicians": "BB", "copy-2-by": "level1", "copy-2-values": "Block B",
    })
    assert ok.status_code == 302
    shown = client.get(url).content.decode()
    assert 'value="Block A"' in shown and shown.count("data-copy=") == 2


def test_allocate_screen_after_issue_shows_message(client, world):
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    api.generate(cid)
    assert b"already issued" in client.get(f"/rounds/{world['rid']}/allocate/").content


def test_generate_and_download(client, world):
    url = f"/rounds/{world['rid']}/generate/"
    r = client.post(url, follow=True)
    assert b"no copies to generate" in r.content.lower() or b"There are no copies" in r.content
    two_copies(world["rid"])
    r = client.post(url, follow=True)
    assert b"Generated 2 workbook" in r.content
    copy = WorkbookCopy.objects.get(round_id=world["rid"], copy_number=1)
    d = client.get(f"/rounds/copy/{copy.pk}/download/")
    assert d.status_code == 200 and "attachment" in d["Content-Disposition"]
    assert f"SX1_{world['contract'].number}_2027-H1-x_copy1_v1.xlsx" in d["Content-Disposition"]
    assert d["Content-Type"].endswith("spreadsheetml.sheet")
    assert b"".join(d.streaming_content)[:2] == b"PK"


def test_download_404_when_not_generated(client, world):
    two_copies(world["rid"])
    copy = WorkbookCopy.objects.filter(round_id=world["rid"]).first()
    assert client.get(f"/rounds/copy/{copy.pk}/download/").status_code == 404


def test_generate_screen_shows_error_messages(client, world):
    two_copies(world["rid"])
    world["contract"].severity_scale.delete()
    r = client.post(f"/rounds/{world['rid']}/generate/", follow=True)
    assert b"no severity scale" in r.content


# ---- commands ---------------------------------------------------------------------------

def test_generate_round_command(world, tmp_path):
    two_copies(world["rid"])
    out = io.StringIO()
    call_command("generate_round", "--round", str(world["rid"]), "--out", str(tmp_path / "o"), stdout=out)
    assert sorted(p.name for p in (tmp_path / "o").iterdir()) == [
        f"SX1_{world['contract'].number}_2027-H1-x_copy1_v1.xlsx", f"SX1_{world['contract'].number}_2027-H1-x_copy2_v1.xlsx"]
    out = io.StringIO()
    call_command("generate_round", "--round", str(world["rid"]), stdout=out)
    assert out.getvalue().count("_v2.xlsx") == 2 and out.getvalue().startswith(str(_media_path()))


def test_generate_round_command_errors(world):
    with pytest.raises(CommandError, match="no live copies"):
        call_command("generate_round", "--round", str(world["rid"]))
    two_copies(world["rid"])
    world["contract"].severity_scale.delete()
    with pytest.raises(CommandError, match="no severity scale"):
        call_command("generate_round", "--round", str(world["rid"]))


def test_create_copy_api(world):
    cid = api.create_copy(world["rid"], 7)
    assert WorkbookCopy.objects.get(pk=cid).copy_number == 7
    with pytest.raises(ValidationError):
        api.create_copy(world["rid"], 7)


def test_column_reorder_on_the_shell_changes_the_generated_workbook(world, client):
    """Stage 4b-2 1.9: a reorder posted to the columns screen moves the column in the next generated workbook."""
    from django.contrib.auth.models import Group

    tid = api.default_template(world["contract"].pk)
    user = get_user_model().objects.create_user("coord", password="x")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    url = f"/rounds/templates/{tid}/columns/"
    ids = list(TemplateField.objects.filter(template_id=tid).order_by("order", "id").values_list("pk", "key"))
    keys = [k for _, k in ids]
    first, second = keys.index("tech_notes"), keys.index("result")
    assert first != second
    swapped = [pk for pk, _ in ids]
    swapped.remove(dict((k, pk) for pk, k in ids)["tech_notes"])
    at = swapped.index(dict((k, pk) for pk, k in ids)["result"])
    swapped.insert(at, dict((k, pk) for pk, k in ids)["tech_notes"])
    r = client.post(url, {"_action": "reorder", "ids": ",".join(str(p) for p in swapped)})
    assert r.status_code in (200, 302)
    (cid,) = api.allocate(world["rid"], [{"technicians": ["AA"], "by": "all"}])
    api.generate(cid)
    header = [c.value for c in read(cid)["CCTV"][1]]
    assert header.index("tech_notes") < header.index("result")
