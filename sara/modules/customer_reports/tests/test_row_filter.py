"""Stage 4a5-1b section 2: the row filter on customer templates."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError

from sara.core.models import AssetClass, ClassGroup, ClientClassCode
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports import api, rows
from sara.modules.customer_reports.models import (
    FILTER_NO_SOURCE, FILTER_NO_VALUES, FILTER_NON_ASSET, CustomerTemplate, TemplateColumn)

from .helpers import make_template
from .pkg_helpers import build_package

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def register_with_codes(codes):
    site = make_site(make_contract())
    group = ClassGroup.objects.get(name="CCTV")
    for i, code in enumerate(codes):
        cls = AssetClass.objects.get_or_create(group=group, name=f"Cls {i}")[0]
        make_asset(site, asset_class=cls)
        if code is not None:
            ClientClassCode.objects.create(client=site.client, asset_class=cls, code=code)
    return site


# -- leave_out_rows ------------------------------------------------------------------------------
def test_leave_out_matches_trimmed_case_insensitive_and_counts():
    data = [{"k": "NA"}, {"k": " na "}, {"k": "Keep"}, {"k": ""}, {"k": None}]
    kept, n = rows.leave_out_rows(data, ("k", ["Na"]))
    assert [r["k"] for r in kept] == ["Keep", "", None] and n == 2


def test_blank_matches_an_empty_cell_only():
    data = [{"k": ""}, {"k": "  "}, {"k": None}, {"k": "x"}, {"k": "(blank)x"}]
    kept, n = rows.leave_out_rows(data, ("k", ["(blank)"]))
    assert [r["k"] for r in kept] == ["x", "(blank)x"] and n == 3


@pytest.mark.parametrize("leave_out", [None, ("", ["a"]), ("k", []), ("k", ["  "])])
def test_no_filter_keeps_every_row(leave_out):
    data = [{"k": "a"}]
    assert rows.leave_out_rows(data, leave_out) == (data, 0)


# -- builders and header -------------------------------------------------------------------------
def test_register_filter_drops_rows_and_recomputes_header():
    site = register_with_codes(["NA", "A1", None])
    full = rows.asset_register(site.pk)
    assert len(full.rows) == 3 and full.left_out == 0
    data = rows.asset_register(site.pk, None, ("client_class_code", ["na"]))
    assert len(data.rows) == 2 and data.left_out == 1
    assert data.header["row_count"] == 2  # header worked out from the kept rows
    blank = rows.asset_register(site.pk, None, ("client_class_code", ["(blank)"]))
    assert len(blank.rows) == 2 and blank.left_out == 1


# -- model ---------------------------------------------------------------------------------------
def tpl_of(kind="asset_register", **kw):
    return make_template(kind=kind, **kw)


def test_values_are_tidied_on_save():
    t = tpl_of(filter_source="status", filter_values=[" NA ", "na", "", "TBC", "  "])
    t.refresh_from_db()
    assert t.filter_values == ["NA", "TBC"]


@pytest.mark.parametrize("kw, field, message", [
    ({"filter_source": "status", "filter_values": []}, "filter_values", FILTER_NO_VALUES),
    ({"filter_source": "", "filter_values": ["x"]}, "filter_source", FILTER_NO_SOURCE),
    ({"filter_source": "location_path", "filter_values": ["x"]}, "filter_source",
     "location_path is not a column source of this template."),
    ({"filter_source": "nope", "filter_values": ["x"]}, "filter_source", "nope is not a column source of this template."),
])
def test_model_refusals(kw, field, message):
    with pytest.raises(ValidationError) as exc:
        tpl_of(**kw)
    assert exc.value.message_dict[field] == [message]


@pytest.mark.parametrize("kind", ["billing", "billing_summary", "service_summary"])
def test_non_asset_kinds_take_no_filter(kind):
    with pytest.raises(ValidationError) as exc:
        tpl_of(kind=kind, filter_source="status", filter_values=["x"])
    assert exc.value.message_dict["filter_source"] == [FILTER_NON_ASSET]


# -- fill ----------------------------------------------------------------------------------------
def test_fill_applies_filter_and_reports_it():
    site = register_with_codes(["NA", "A1", "A2"])
    t = tpl_of(client=site.client, data=build_package(), first_data_row=5,
               filter_source="client_class_code", filter_values=["NA"])
    TemplateColumn.objects.create(template=t, letter="A", source_key="asset_ref")
    _, report = api.fill(t.pk, {"site_id": site.pk})
    assert report["rows_written"] == 2 and report["left_out"] == 1
    assert report["filter"] == "Client class code is NA"
    t.filter_source, t.filter_values = "", []
    t.save()
    _, report = api.fill(t.pk, {"site_id": site.pk})
    assert report["rows_written"] == 3 and report["left_out"] == 0 and report["filter"] == ""


# -- editor panel --------------------------------------------------------------------------------
def coord(client):
    u = get_user_model().objects.create_user("coordinator")
    u.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(u)


def test_panel_saves_clears_and_refuses(client):
    coord(client)
    t = tpl_of()
    url = f"/customer-reports/{t.pk}/filter/"
    assert "Leave out rows" in client.get(f"/customer-reports/{t.pk}/").content.decode()
    r = client.post(url, {"filter_source": "status", "filter_values": "retired\n Gone \n"})
    assert r.status_code == 302
    t.refresh_from_db()
    assert t.filter_source == "status" and t.filter_values == ["retired", "Gone"]
    bad = client.post(url, {"filter_source": "status", "filter_values": ""})
    assert bad.status_code == 200 and FILTER_NO_VALUES in bad.content.decode()
    t.refresh_from_db()
    assert t.filter_values == ["retired", "Gone"]  # nothing saved
    client.post(url, {"filter_source": "", "filter_values": ""})
    t.refresh_from_db()
    assert t.filter_source == "" and t.filter_values == []


@pytest.mark.parametrize("kind", ["billing", "service_summary"])
def test_panel_hidden_and_action_refused_for_non_asset_kinds(client, kind):
    coord(client)
    t = tpl_of(kind=kind)
    assert "Leave out rows" not in client.get(f"/customer-reports/{t.pk}/").content.decode()
    r = client.post(f"/customer-reports/{t.pk}/filter/", {"filter_source": "status", "filter_values": "x"})
    assert r.status_code == 404


def test_copy_to_client_keeps_the_filter(client):
    coord(client)
    t = tpl_of(filter_source="status", filter_values=["retired"])
    other = make_contract().client
    client.post(f"/customer-reports/{t.pk}/copy/", {"client": other.pk})
    new = CustomerTemplate.objects.get(client=other, name=t.name)
    assert new.filter_source == "status" and new.filter_values == ["retired"]


def test_fill_screen_shows_the_left_out_line(client):
    coord(client)
    site = register_with_codes(["NA", "A1"])
    t = tpl_of(client=site.client, data=build_package(), first_data_row=5,
               filter_source="client_class_code", filter_values=["NA"])
    TemplateColumn.objects.create(template=t, letter="A", source_key="asset_ref")
    client.post("/customer-reports/fill/", {"kind": "asset_register", "site": site.pk, "template": t.pk})
    page = client.get("/customer-reports/fill/?report=last").content.decode()
    assert "1 row left out: Client class code is NA." in page
