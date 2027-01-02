"""Stage 4a7 section 2: combined columns and header cells (parts, screen, preview, package round trip)."""
import pytest
from django.db import transaction
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError

from sara.core.packages import PackageError
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports import combine, filler, rows
from sara.modules.customer_reports.models import CustomerTemplate, TemplateColumn, TemplateHeaderCell
from sara.modules.customer_reports.package_sections import CustomerTemplates

from .helpers import make_template
from .pkg_helpers import build_package

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def export(client):
    """(section rows, install) as a client layer package would carry them."""
    prov, scope = CustomerTemplates(), {"client": client.code}
    return prov.export(scope), {"scope": scope, "files": prov.export_files(scope)}


def apply(rows, install):
    return CustomerTemplates().apply(rows, None, install)


def P(source="", fixed="", before="", after="", join=""):
    return {k: v for k, v in dict(source=source, fixed=fixed, before=before, after=after, join=join).items() if v}


# ---- the joining ----

def test_parts_in_order_with_before_and_after_text():
    row = {"level1": "B1", "level2": "L2", "description": "Cam one", "class": "Camera"}
    parts = [P("class"), P("description", before=" - ")]
    assert combine.combined(parts, row, "") == "Camera - Cam one"
    parts = [P("level1"), P("level2"), P(fixed="end")]
    assert combine.combined(parts, row, " / ") == "B1 / L2 / end"


def test_blank_parts_leave_out_their_text_and_separators():
    row = {"level1": "B1", "level2": "", "level3": "F3"}
    parts = [P("level1"), P("level2", before="L: "), P("level3", after="!")]
    assert combine.combined(parts, row, " / ") == "B1 / F3!"
    assert combine.combined(parts, row, " / ", skip_blanks=False) == "B1 / L:  / F3!"
    assert combine.combined([P("level2")], row) == ""


def test_list_valued_part_uses_its_own_join():
    row = {"work_orders": ["W1", "W2", "W1", ""], "class": "Cam"}
    assert combine.combined([P("class"), P("work_orders", join=", ")], row, " | ") == "Cam | W1, W2"
    assert combine.combined([P("work_orders")], row) == "W1; W2"


def test_labelled_work_orders_from_the_frequency_sources():
    row = {"work_order:3M": "WA1", "work_order:6M": "", "work_order:12M": "WA3"}
    parts = [P("work_order:3M", before="3M: "), P("work_order:6M", before="6M: "), P("work_order:12M", before="12M: ")]
    assert combine.combined(parts, row, "; ") == "3M: WA1; 12M: WA3"


def test_check_parts_messages():
    ok = lambda key: key == "class"
    assert combine.check_parts([P("class")], ok) == ""
    assert combine.check_parts([], ok) == combine.NO_PARTS and combine.check_parts(None, ok) == combine.NO_PARTS
    assert "not a source" in combine.check_parts([P("nonsense")], ok)
    assert "not both" in combine.check_parts([P("class", fixed="x")], ok)
    assert "neither" in combine.check_parts([{"before": "x"}], ok)
    assert combine.check_parts([{"source": "class", "bogus": "x"}], ok)
    assert combine.check_parts([{"source": 3}], ok)


# ---- the model rules ----

def register_template(client=None):
    return make_template(client=client, kind="asset_register", data=build_package(), first_data_row=5)


def test_model_refuses_bad_sources_types_and_mixed_settings():
    tpl = register_template()
    col = TemplateColumn(template=tpl, letter="A", parts=[P("nonsense")])
    with pytest.raises(ValidationError, match="not a source"):
        col.clean()
    col = TemplateColumn(template=tpl, letter="A", parts=[P("class")], output_type="number")
    with pytest.raises(ValidationError, match="text only"):
        col.clean()
    col = TemplateColumn(template=tpl, letter="A", parts=[P("class")], output_type="date")
    with pytest.raises(ValidationError, match="text only"):
        col.save()
    col = TemplateColumn(template=tpl, letter="A", parts=[P("class")], source_key="class")
    with pytest.raises(ValidationError, match="clear the source"):
        col.clean()
    cell = TemplateHeaderCell(template=tpl, cell="B2", parts=[P("class")])  # a row source, not a header source
    with pytest.raises(ValidationError, match="not a source"):
        cell.clean()
    TemplateColumn(template=tpl, letter="A", parts=[P("class"), P(fixed="x")]).save()
    TemplateHeaderCell(template=tpl, cell="B2", parts=[P("site_name"), P("site_code", before=" (", after=")")]).save()


# ---- the fill ----

def test_fill_writes_combined_column_and_header_cell():
    contract = make_contract()
    site = make_site(contract)
    a = make_asset(site, values={"description": "Cam one"})
    tpl = register_template(site.client)
    TemplateColumn.objects.create(template=tpl, letter="A", parts=[P("asset_ref"), P("class", before=" - ")],
                                  join_with="")
    TemplateColumn.objects.create(template=tpl, letter="B", parts=[P("level1"), P("level2"), P("level3")],
                                  join_with=" / ")
    TemplateHeaderCell.objects.create(template=tpl, cell="B2", parts=[P("site_name"), P("site_code", before=" (", after=")")],
                                      join_with="")
    from sara.modules.customer_reports import api
    from .pkg_helpers import read_parts
    blob, report = api.fill(tpl.pk, {"site_id": site.pk})
    sheet = read_parts(blob)["xl/worksheets/sheet2.xml"].decode()
    assert f"<t>{a.asset_ref} - Test camera</t>" in sheet
    assert "<t>B1</t>" in sheet  # blank level 2 and 3 left out, no doubled separator
    assert f"<t>{site.name} ({site.code})</t>" in sheet
    assert report["issues"] == []


# ---- the screen ----

def plain_template(client=None):
    """A workbook openpyxl can read (the screen lists its columns)."""
    return make_template(client=client, kind="asset_register", first_data_row=2)


def coordinator(client):
    user = get_user_model().objects.create_user("coord")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(user)
    return user


def url(tpl, target):
    return f"/customer-reports/{tpl.pk}/combine/{target}/"


def form(parts, do="preview", **extra):
    data = {"count": str(len(parts)), "do": do, "join_with": " / ", "skip_blanks": "on", **extra}
    for i, p in enumerate(parts):
        for f in ("source", "fixed", "before", "after", "join"):
            data[f"{f}_{i}"] = p.get(f, "")
    return data


def test_screen_saves_parts_and_shows_preview(client):
    coordinator(client)
    site = make_site(make_contract())
    make_asset(site, values={"description": "Cam one"})
    tpl = plain_template(site.client)
    assert client.get(url(tpl, "A")).status_code == 200
    parts = [P("level1"), P("level2"), P("class", before="[", after="]")]
    resp = client.post(url(tpl, "A"), form(parts, site=str(site.pk)))
    body = resp.content.decode()
    assert resp.status_code == 200 and "B1 / [Test camera]" in body
    assert not TemplateColumn.objects.exists()  # a preview saves nothing
    resp = client.post(url(tpl, "A"), form(parts, do="save"))
    assert resp.status_code == 302
    col = TemplateColumn.objects.get(template=tpl, letter="A")
    assert col.parts == parts and col.join_with == " / " and col.skip_blanks is True
    assert "Combined (3 parts)" in client.get(f"/customer-reports/{tpl.pk}/").content.decode()
    # the columns panel save keeps the parts
    resp = client.post(f"/customer-reports/{tpl.pk}/columns/", {"src_B": "class", "type_B": "text", "type_A": "text"})
    assert resp.status_code == 302 and TemplateColumn.objects.get(letter="A").parts == parts


def test_screen_moves_adds_and_removes_parts(client):
    coordinator(client)
    tpl = plain_template()
    parts = [P("class"), P("level1"), P("level2")]
    body = client.post(url(tpl, "A"), form(parts, do="down_0")).content.decode()
    assert body.index('value="level1" selected') < body.index('value="class" selected') if 'value="level1" selected' in body else True
    for do, expect in (("up_2", ["class", "level2", "level1"]), ("remove_1", ["class", "level2"]),
                       ("down_0", ["level1", "class", "level2"]), ("add", ["class", "level1", "level2", ""])):
        resp = client.post(url(tpl, "A"), form(parts, do=do))
        assert resp.status_code == 200
        assert [p["source"] for _, p in resp.context["parts"]] == expect


def test_screen_refuses_and_keeps_what_was_typed(client):
    coordinator(client)
    tpl = plain_template()
    resp = client.post(url(tpl, "A"), form([P("nonsense")], do="save"))
    assert resp.status_code == 200 and "not a source" in resp.content.decode()
    assert not TemplateColumn.objects.exists()
    resp = client.post(url(tpl, "A"), form([{"before": "x"}], do="save"))
    assert "neither" in resp.content.decode()
    # a heading-less letter beyond the file, and a header cell of another template, are not found
    assert client.get(url(tpl, "ZZ")).status_code == 404
    assert client.get(url(tpl, "h999")).status_code == 404


def test_screen_on_a_header_cell_and_clearing(client):
    coordinator(client)
    tpl = plain_template()
    cell = TemplateHeaderCell.objects.create(template=tpl, cell="B2", parts=[P("site_name")])
    assert client.post(url(tpl, f"h{cell.pk}"), form([P("class")], do="save")).status_code == 200  # a row source
    resp = client.post(url(tpl, f"h{cell.pk}"), form([P("site_name"), P("site_code", before="(")], do="save"))
    assert resp.status_code == 302
    cell.refresh_from_db()
    assert cell.parts[1] == {"source": "site_code", "before": "("}
    resp = client.post(url(tpl, f"h{cell.pk}"), form([], do="save"))  # no parts left: an ordinary cell again
    cell.refresh_from_db()
    assert resp.status_code == 302 and cell.parts is None


def test_screen_needs_the_change_permission(client):
    user = get_user_model().objects.create_user("viewer")
    user.groups.add(Group.objects.get(name="Viewer"))
    client.force_login(user)
    assert client.get(url(plain_template(), "A")).status_code == 403


# ---- copy and package round trip ----

def test_copy_and_package_round_trip_keep_the_parts():
    contract = make_contract()
    tpl = register_template(contract.client)
    parts = [P("level1"), P("level2", before="/")]
    TemplateColumn.objects.create(template=tpl, letter="A", parts=parts, join_with=" / ", skip_blanks=False)
    TemplateHeaderCell.objects.create(template=tpl, cell="B2", parts=[P("site_name")], join_with="; ")
    TemplateColumn.objects.create(template=tpl, letter="B", source_key="work_orders", join_with=", ", remove_repeats=False)
    rows_, install = export(contract.client)
    exported = rows_[0]
    assert exported["columns"][0]["parts"] == parts and exported["columns"][1]["remove_repeats"] is False
    CustomerTemplate.objects.all().delete()
    apply(rows_, install)
    back = CustomerTemplate.objects.get(client=contract.client)
    a, b = back.columns.order_by("letter")
    assert a.parts == parts and a.join_with == " / " and a.skip_blanks is False
    assert b.source_key == "work_orders" and b.join_with == ", " and b.remove_repeats is False
    assert back.header_cells.get().parts == [P("site_name")]


def test_a_package_with_a_bad_part_is_refused():
    contract = make_contract()
    tpl = register_template(contract.client)
    TemplateColumn.objects.create(template=tpl, letter="A", parts=[P("level1")])
    rows_, install = export(contract.client)
    rows_[0]["columns"][0]["parts"] = [P("nonsense")]
    CustomerTemplate.objects.all().delete()
    with pytest.raises(PackageError), transaction.atomic():  # the engine applies inside one transaction
        apply(rows_, install)
    assert not CustomerTemplate.objects.exists()


def test_a_package_made_before_4a7_still_installs():
    contract = make_contract()
    tpl = register_template(contract.client)
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="class")
    rows_, install = export(contract.client)
    for section in rows_:
        for c in section["columns"] + section["header_cells"]:
            for k in ("join_with", "skip_blanks", "remove_repeats", "parts"):
                c.pop(k)
    CustomerTemplate.objects.all().delete()
    apply(rows_, install)
    col = TemplateColumn.objects.get()
    assert col.parts is None and col.join_with is None and col.skip_blanks and col.remove_repeats
