"""Brief 10.4 to 10.6: the four reports, audience, Excel and CSV."""
import io
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import override_settings
from openpyxl import load_workbook

from sara.core.models import Asset, Defect
from sara.modules.billing.models import BillingLine
from sara.modules.billing.tests.helpers import GOOD, W
from sara.modules.reports import data
from sara.modules.reports.excel import billing_csv, workbook_bytes
from sara.modules.returns import api as returns_api
from tests.layout_helpers import add_source, index_of

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def approved(w, n=2):
    w.stage([(r, dict(GOOD)) for r in w.refs[:n]])
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    return w


def user_in(role):
    u = get_user_model().objects.create_user(role.lower())
    u.groups.add(Group.objects.get(name=role))
    return u


def test_asset_register_one_row_per_asset_and_customer_view(w):
    rep = data.asset_register(w.site.pk)
    cols = rep["sections"][0]["columns"]
    rows = rep["sections"][0]["rows"]
    assert len(rows) == Asset.objects.filter(site=w.site).count()
    # The default layout (4a8 A4): no internal asset ref, no client group or class code.
    assert cols[:10] == ["Location", "Class", "Description", "Barcode", "Serial", "Make", "Model", "Status",
                         "Last serviced", "Work orders (all)"]
    assert "Asset ref" not in cols and "Client group code" not in cols and "Client class code" not in cols
    cust = data.asset_register(w.site.pk, customer=True)["sections"][0]["columns"]
    assert len(cust) <= len(cols)
    add_source(w.site.client_id, "asset_ref")
    assert "Asset ref" not in data.asset_register(w.site.pk)["sections"][0]["columns"]  # Admins only
    assert data.asset_register(w.site.pk, admin=True)["sections"][0]["columns"][-1] == "Asset ref"


def test_asset_register_last_serviced(w):
    approved(w, 1)
    add_source(w.site.client_id, "asset_ref")
    rep = data.asset_register(w.site.pk, admin=True)
    ref, served = index_of(rep, "Asset ref"), index_of(rep, "Last serviced")
    rows = {r[ref]: r for r in rep["sections"][0]["rows"]}
    assert rows[w.refs[0]][served] == GOOD["date_serviced"]  # the date the result carries (GOOD is built at import; a run across midnight Perth differs from today)
    assert rows[w.refs[1]][served] in (None, "")


def test_assurance_counts(w):
    approved(w, 3)
    rep = data.assurance(w.round_id)
    total = rep["sections"][0]["rows"]
    assert rep["sections"][0]["columns"][3:5] == ["Due", "Serviced"]
    due = sum(r[3] for r in total)
    served = sum(r[4] for r in total)
    missing = sum(r[7] for r in total)
    assert served == 3 and due == served + missing
    assert len(rep["sections"][1]["rows"]) == missing
    grouped = data.assurance(w.round_id, group_by="technician")
    assert any(r[2] == "DT1" for r in grouped["sections"][0]["rows"])


def test_defect_report_sorted_and_customer_view_hides_estimates(w):
    approved(w, 1)
    sev = Defect._meta.get_field("severity").related_model.objects.order_by("rank")[0]
    Defect.objects.create(asset=Asset.objects.get(asset_ref=w.refs[0]), description="Bent", severity=sev,
                          material_required="bolt")
    internal = data.defects(w.site.pk)["sections"][0]
    customer = data.defects(w.site.pk, customer=True)["sections"][0]
    assert "Material required" in internal["columns"] and "Material required" not in customer["columns"]
    assert len(internal["rows"]) == 1 and internal["rows"][0][3] == "Bent"
    assert data.defects(w.site.pk, status="closed")["sections"][0]["rows"] == []


def test_billing_report_subtotals_totals_and_export(w):
    approved(w, 2)
    rep = data.billing(w.round_id)
    lines = BillingLine.objects.filter(round_id=w.round_id)
    subtotals = [s["rows"][-1][-1] for s in rep["sections"] if s["heading"].startswith("Client WO")]
    assert sum(subtotals) == sum(x.total for x in lines)
    totals = {r[0]: r[1] for r in rep["sections"][-2]["rows"]}
    assert totals["Subtotal"] == sum(x.total for x in lines)
    assert rep["banner"] == ""  # one copy, so the round is approved
    csv = billing_csv(__import__("sara.modules.billing.api", fromlist=["x"]).lines_for_round(w.round_id))
    assert csv.startswith(b"\xef\xbb\xbfcontract_number,client_wo,contractor_wo,asset_ref,client_asset_id,class,")
    assert len(csv.decode("utf-8-sig").splitlines()) == lines.count() + 1


def test_excel_matches_page(w):
    rep = data.asset_register(w.site.pk)
    ws = load_workbook(io.BytesIO(workbook_bytes(rep))).active
    values = [[c for c in row] for row in ws.iter_rows(values_only=True)]
    add_source(w.site.client_id, "asset_ref")
    rep = data.asset_register(w.site.pk, admin=True)
    ws = load_workbook(io.BytesIO(workbook_bytes(rep))).active
    values = [[c for c in row] for row in ws.iter_rows(values_only=True)]
    columns = rep["sections"][0]["columns"]
    assert [columns] == [r for r in values if r[0] == columns[0]]
    ref = columns.index("Asset ref")
    assert len([r for r in values if r[ref] in w.refs]) == len(w.refs)


def test_pages_roles_and_downloads(w, client):
    approved(w, 1)
    coord = user_in("Coordinator")
    client.force_login(coord)
    for url in ("/reports/", f"/reports/asset-register/?site={w.site.pk}", f"/reports/assurance/?round={w.round_id}",
                f"/reports/defects/?site={w.site.pk}", f"/reports/billing/?round={w.round_id}"):
        assert client.get(url).status_code == 200, url
    r = client.get(f"/reports/billing/?round={w.round_id}&export=csv")
    assert r["Content-Type"].startswith("text/csv") and r.content.startswith(b"\xef\xbb\xbf")
    assert BillingLine.objects.filter(exported_at__isnull=True).count() == 0
    assert b"Exported" in client.get(f"/reports/billing/?round={w.round_id}").content
    x = client.get(f"/reports/assurance/?round={w.round_id}&export=xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    viewer = user_in("Viewer")
    client.force_login(viewer)
    assert client.get(f"/reports/billing/?round={w.round_id}").status_code == 403
    page = client.get(f"/reports/defects/?site={w.site.pk}&view=internal").content
    assert b"Material required" not in page and b"View: Customer" in page
