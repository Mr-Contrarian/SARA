"""The editor screens (stage 4a3 brief 5)."""
import io

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from sara.core.models import Client
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports import editor, layout
from sara.modules.customer_reports.models import CustomerTemplate, TemplateColumn, TemplateFill, TemplateHeaderCell

from .helpers import make_template, tiny_workbook

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def user_in(role):
    u = get_user_model().objects.create_user(role.lower())
    u.groups.add(Group.objects.get(name=role))
    return u


@pytest.fixture
def coord(client):
    client.force_login(user_in("Coordinator"))
    return client


def url(tpl, action=""):
    return f"/customer-reports/{tpl.pk}/{action + '/' if action else ''}"


def workbook_with_formula() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    for i, h in enumerate(["Ref", "Class", "Total", "Notes"], start=1):
        ws.cell(row=1, column=i, value=h)
    ws["C2"] = "=A2&B2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---- permissions and menu ----

def test_viewer_cannot_open_editor_or_see_menu(client):
    client.force_login(user_in("Viewer"))
    for path in ("/customer-reports/", "/customer-reports/new/"):
        assert client.get(path).status_code == 403
    assert "Customer templates" not in client.get("/").content.decode()


def test_menu_entry_for_coordinator(coord):
    assert "Customer templates" in coord.get("/").content.decode()


def test_list_shows_templates_by_client(coord):
    tpl = make_template(name="Handover")
    page = coord.get("/customer-reports/").content.decode()
    assert "Handover" in page and tpl.client.name in page and "Active" in page
    assert "No customer templates yet" not in page


def test_empty_list(coord):
    assert "No customer templates yet" in coord.get("/customer-reports/").content.decode()


# ---- upload ----

def upload(coord, client_obj, **over):
    data = {"client": client_obj.pk, "name": "Handover", "kind": "round_handover",
            "file": SimpleUploadedFile("t.xlsx", tiny_workbook())}
    data.update(over)
    return coord.post("/customer-reports/new/", data)


def test_upload_creates_template_and_opens_it(coord):
    c = make_contract().client
    resp = upload(coord, c)
    tpl = CustomerTemplate.objects.get(name="Handover")
    assert resp.status_code == 302 and resp.url == url(tpl)
    assert tpl.sheet_name == "Data" and tpl.first_data_row == 2 and tpl.version == 1


def test_upload_refuses_macro_or_non_xlsx(coord):
    c = make_contract().client
    resp = upload(coord, c, file=SimpleUploadedFile("t.xlsm", b"not a zip"))
    assert "Upload the customer&#x27;s template as an .xlsx file (macro workbooks are not supported)." in resp.content.decode()
    assert not CustomerTemplate.objects.exists()


def test_upload_refuses_missing_fields_and_duplicate_name(coord):
    c = make_contract().client
    resp = coord.post("/customer-reports/new/", {})
    page = resp.content.decode()
    for text in ("Choose the client.", "Give the template a name.", "Choose the kind of report.", "Choose the customer&#x27;s .xlsx file."):
        assert text in page
    make_template(client=c, name="Handover")
    page = upload(coord, c).content.decode()
    assert f"{c.name} already has a template named &#x27;Handover&#x27;." in page


# ---- template panel ----

def test_detail_lists_columns_with_headings_and_formula_flag(coord):
    tpl = make_template(data=workbook_with_formula(), first_data_row=2)
    page = coord.get(url(tpl)).content.decode()
    for head in ("Ref", "Class", "Total", "Notes"):
        assert f"<td>{head}</td>" in page
    assert page.count("Formula (kept)") == 1
    assert 'name="src_C"' not in page and 'name="src_A"' in page


def test_save_template_panel_sheet_and_row(coord):
    tpl = make_template(data=tiny_workbook(sheets=("Data", "Other")))
    resp = coord.post(url(tpl, "template"), {"name": "Renamed", "sheet_name": "Other", "first_data_row": "3"})
    assert resp.status_code == 302
    tpl.refresh_from_db()
    assert (tpl.name, tpl.sheet_name, tpl.first_data_row) == ("Renamed", "Other", 3)


@pytest.mark.parametrize("post, message", [
    ({"name": "x", "sheet_name": "Data", "first_data_row": "1"}, "The first data row must be 2 or more."),
    ({"name": "x", "sheet_name": "Data", "first_data_row": "abc"}, "must be a whole number"),
    ({"name": "x", "sheet_name": "Nope", "first_data_row": "2"}, "The file has no sheet &#x27;Nope&#x27;."),
    ({"name": "", "sheet_name": "Data", "first_data_row": "2"}, "Give the template a name."),
])
def test_template_panel_refusals_show_beside_the_field(coord, post, message):
    tpl = make_template()
    resp = coord.post(url(tpl, "template"), post)
    assert resp.status_code == 200 and message in resp.content.decode()
    tpl.refresh_from_db()
    assert tpl.first_data_row == 2


def test_template_panel_refuses_duplicate_name(coord):
    tpl = make_template(name="A")
    make_template(client=tpl.client, name="B")
    resp = coord.post(url(tpl, "template"), {"name": "B", "sheet_name": "Data", "first_data_row": "2"})
    assert "already has a template named &#x27;B&#x27;." in resp.content.decode()


# ---- columns ----

def test_save_columns_maps_and_clears(coord):
    tpl = make_template(kind="asset_register")
    post = {"src_A": "asset_ref", "type_A": "text", "fixed_B": "Demo", "type_B": "text",
            "src_C": "status", "map_C": "active = In service\nremoved = Gone", "type_C": "text"}
    assert coord.post(url(tpl, "columns"), post).status_code == 302
    cols = {c.letter: c for c in tpl.columns.all()}
    assert set(cols) == {"A", "B", "C"}
    assert cols["B"].fixed_text == "Demo" and cols["C"].value_map == {"active": "In service", "removed": "Gone"}
    page = coord.get(url(tpl)).content.decode()
    assert "active = In service" in page
    coord.post(url(tpl, "columns"), {"src_A": "asset_ref", "type_A": "text"})
    assert set(tpl.columns.values_list("letter", flat=True)) == {"A"}


def test_columns_refusals_beside_the_field_and_nothing_saved(coord):
    tpl = make_template(kind="asset_register")
    post = {"src_A": "asset_ref", "type_A": "text", "src_B": "defect_id", "type_B": "text",
            "src_C": "asset_ref", "fixed_C": "x", "type_C": "text", "map_A": "no equals sign", "type_Z": "text"}
    resp = coord.post(url(tpl, "columns"), post)
    page = resp.content.decode()
    assert resp.status_code == 200
    assert "&#x27;defect_id&#x27; is not a source of the Asset register template kind." in page
    assert "Choose a source or fixed text, not both." in page
    assert "Line 1: write SARA value = customer word." in page
    assert not tpl.columns.exists()


def test_formula_columns_are_never_saved(coord):
    tpl = make_template(data=workbook_with_formula(), kind="asset_register")
    coord.post(url(tpl, "columns"), {"src_A": "asset_ref", "src_C": "class", "type_A": "text", "type_C": "text"})
    assert set(tpl.columns.values_list("letter", flat=True)) == {"A"}


def test_location_path_options_round_trip(coord):
    tpl = make_template(kind="asset_register")
    coord.post(url(tpl, "columns"), {"src_A": "location_path", "type_A": "text", "psep_A": " > ", "lsep_A": "|"})
    col = tpl.columns.get(letter="A")
    assert (col.path_include_site, col.path_site_separator, col.path_level_separator) == (False, " > ", "|")
    page = coord.get(url(tpl)).content.decode()
    assert 'name="psep_A"' in page and 'value=" &gt; "' in page


# ---- header cells ----

def test_header_cells_add_edit_delete(coord):
    tpl = make_template(kind="round_handover")
    coord.post(url(tpl, "headers"), {"hcell_new": "b4", "hfixed_new": "Demo", "htype_new": "text"})
    cell = tpl.header_cells.get()
    assert (cell.cell, cell.fixed_text) == ("B4", "Demo")
    key = f"h{cell.pk}"
    coord.post(url(tpl, "headers"), {f"hcell_{key}": "B5", f"hsrc_{key}": "date_serviced", f"htype_{key}": "date"})
    cell.refresh_from_db()
    assert (cell.cell, cell.source_key, cell.output_type) == ("B5", "date_serviced", "date")
    coord.post(url(tpl, "headers"), {f"hcell_{key}": "B5", f"hdel_{key}": "on"})
    assert not tpl.header_cells.exists()


def test_header_refusals(coord):
    tpl = make_template(kind="asset_register")
    resp = coord.post(url(tpl, "headers"), {"hcell_new": "4B", "hsrc_new": "report_date", "htype_new": "text"})
    assert "4B" in resp.content.decode() and not tpl.header_cells.exists()
    resp = coord.post(url(tpl, "headers"), {"hcell_new": "B4", "htype_new": "text", "hfixed_new": ""})
    assert "Choose a source or fixed text." in resp.content.decode()
    resp = coord.post(url(tpl, "headers"), {"hcell_new": "B4", "hsrc_new": "report_date", "hfixed_new": "x"})
    assert "Choose a source or fixed text, not both." in resp.content.decode()


def test_header_swap_and_duplicate(coord):
    tpl = make_template(kind="asset_register")
    a = TemplateHeaderCell.objects.create(template=tpl, cell="B4", fixed_text="one")
    b = TemplateHeaderCell.objects.create(template=tpl, cell="B5", fixed_text="two")
    post = {f"hcell_h{a.pk}": "B5", f"hfixed_h{a.pk}": "one", f"hcell_h{b.pk}": "B4", f"hfixed_h{b.pk}": "two"}
    assert coord.post(url(tpl, "headers"), post).status_code == 302
    a.refresh_from_db()
    b.refresh_from_db()
    assert (a.cell, b.cell) == ("B5", "B4")
    post[f"hcell_h{b.pk}"] = "B5"
    assert "B5 is already used on this template." in coord.post(url(tpl, "headers"), post).content.decode()


# ---- replace, copy, toggle, preview ----

def test_replace_file_bumps_version_keeps_mappings_rereads_headings(coord):
    tpl = make_template(kind="asset_register")
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    new = tiny_workbook(headings=("Asset", "Kind", "Remarks", "Extra"))
    resp = coord.post(url(tpl, "replace"), {"file": SimpleUploadedFile("n.xlsx", new)})
    assert resp.status_code == 302
    tpl.refresh_from_db()
    assert tpl.version == 2 and tpl.columns.get().source_key == "asset_ref"
    page = coord.get(url(tpl)).content.decode()
    assert "<td>Extra</td>" in page and "<td>Ref</td>" not in page


def test_replace_file_refusals_leave_template_unchanged(coord):
    tpl = make_template()
    before = tpl.file.name
    page = coord.post(url(tpl, "replace"), {"file": SimpleUploadedFile("n.xlsm", b"junk")}).content.decode()
    assert "macro workbooks are not supported" in page
    page = coord.post(url(tpl, "replace"), {"file": SimpleUploadedFile("n.xlsx", tiny_workbook(sheets=("Other",)))}).content.decode()
    assert "The file has no sheet &#x27;Data&#x27;." in page
    assert "Choose the customer&#x27;s new .xlsx file." in coord.post(url(tpl, "replace"), {}).content.decode()
    tpl.refresh_from_db()
    assert tpl.version == 1 and tpl.file.name == before


def test_copy_to_client_copies_mappings_and_refuses_duplicates(coord):
    tpl = make_template(kind="round_handover", name="H")
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref", value_map={"a": "b"})
    TemplateHeaderCell.objects.create(template=tpl, cell="B4", fixed_text="x")
    other = Client.objects.create(code="OTH", name="Other Client")
    resp = coord.post(url(tpl, "copy"), {"client": other.pk})
    new = CustomerTemplate.objects.get(client=other)
    assert resp.status_code == 302 and resp.url == url(new) and new.name == "H"
    assert new.columns.get().value_map == {"a": "b"} and new.header_cells.get().cell == "B4"
    assert new.file.name != tpl.file.name
    page = coord.post(url(tpl, "copy"), {"client": other.pk}).content.decode()
    assert "Other Client already has a template named &#x27;H&#x27;." in page
    assert "Choose another client." in coord.post(url(tpl, "copy"), {"client": tpl.client_id}).content.decode()


def test_toggle_active(coord):
    tpl = make_template()
    coord.post(url(tpl, "toggle"))
    tpl.refresh_from_db()
    assert not tpl.active
    coord.post(url(tpl, "toggle"))
    tpl.refresh_from_db()
    assert tpl.active


def test_unknown_action_and_get_not_allowed(coord):
    tpl = make_template()
    assert coord.post(url(tpl, "bogus")).status_code == 404
    assert coord.get(url(tpl, "toggle")).status_code == 405


def test_preview_downloads_and_records_a_fill(coord):
    site = make_site(make_contract())
    make_asset(site)
    tpl = make_template(client=site.client, kind="asset_register")
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    resp = coord.post(url(tpl, "preview"), {"site": site.pk})
    assert resp.status_code == 200 and resp.content[:2] == b"PK" and TemplateFill.objects.count() == 1
    ws = load_workbook(io.BytesIO(resp.content))["Data"]
    assert ws["A2"].value
    page = coord.get("/customer-reports/fill/?report=last").content.decode()
    assert "1 row written" in page


def test_preview_refusal_is_shown(coord):
    tpl = make_template(kind="round_handover")
    page = coord.post(url(tpl, "preview"), {"round": ""}).content.decode()
    assert 'role="alert"' in page and not TemplateFill.objects.exists()


def test_preview_billing_needs_billing_permission(client):
    tpl = make_template(kind="billing")
    client.force_login(user_in("Viewer"))
    assert client.post(url(tpl, "preview"), {}).status_code == 403
    client.force_login(user_in("Coordinator"))
    assert client.post(url(tpl, "preview"), {}).status_code == 200


# ---- helpers ----

def test_value_map_text_round_trip():
    parsed, err = editor.parse_value_map("Good = 2\n\n Fair=3 ")
    assert parsed == {"Good": "2", "Fair": "3"} and not err
    assert editor.parse_value_map("=x")[1].startswith("Line 1")
    assert editor.value_map_text(parsed) == "Good = 2\nFair = 3"


def test_layout_reads_columns_formula_and_edges():
    data = workbook_with_formula()
    cols = layout.read_columns(data, "Data", 2)
    assert [c["letter"] for c in cols] == ["A", "B", "C", "D"]
    assert [c["formula"] for c in cols] == [False, False, True, False]
    assert layout.read_columns(data, "Missing", 2) == []
    assert layout.read_columns(data, "Data", 1) == []


def test_level_separators_same_blank_and_text_round_trip(coord):
    tpl = make_template(kind="asset_register")
    coord.post(url(tpl, "columns"), {"src_A": "location_path", "type_A": "text", "lsep_A": "/",
                                     "psame2_A": "on", "psep2_A": "ignored", "psep3_A": "", "psep4_A": " "})
    col = tpl.columns.get(letter="A")
    assert (col.path_separator_2, col.path_separator_3, col.path_separator_4) == (None, "", " ")
    page = coord.get(url(tpl)).content.decode()
    assert 'name="psame2_A" checked' in page and 'name="psame3_A"' in page and 'name="psame3_A" checked' not in page
    other = Client.objects.create(code="OTH", name="Other")
    coord.post(url(tpl, "copy"), {"client": other.pk})
    copy = TemplateColumn.objects.get(template__client=other, letter="A")
    assert (copy.path_separator_2, copy.path_separator_3, copy.path_separator_4) == (None, "", " ")


def test_billing_summary_template_offers_total_and_sor_code(coord):
    tpl = make_template(kind="billing_summary")
    page = coord.get(url(tpl)).content.decode()
    assert "SOR code" in page and "Total (sum of the rows)" in page
    coord.post(url(tpl, "headers"), {"hcell_new": "B4", "hsrc_new": "total", "htype_new": "number"})
    assert tpl.header_cells.get().source_key == "total"
    other = make_template(kind="asset_register", name="Reg")
    coord.post(url(other, "headers"), {"hcell_new": "B4", "hsrc_new": "total", "htype_new": "number"})
    assert not other.header_cells.exists()


def test_billing_summary_preview_is_refused_without_the_billing_right(client):
    from django.contrib.auth.models import Permission
    u = get_user_model().objects.create_user("noprice")
    u.user_permissions.add(Permission.objects.get(codename="change_customertemplate"))
    client.force_login(u)
    tpl = make_template(kind="billing_summary")
    assert client.post(url(tpl, "preview"), {"round": 1}).status_code == 403
