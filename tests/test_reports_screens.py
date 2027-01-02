"""Brief 8 and 10.10: the Reports menu, hidden reports, Re-check button, audience in pages and Excel, coverage dash."""
import io
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import override_settings
from openpyxl import load_workbook

from sara.core import registry
from sara.core.models import ClassGroup, Field, Frequency
from sara.modules.billing.tests.helpers import GOOD, W
from sara.modules.reports import api as reports_api
from sara.modules.reports import data
from sara.modules.reports.excel import workbook_bytes
from sara.modules.rounds import api as rounds_api
from sara.modules.work_order_rules.models import WorkOrderRule
from tests.layout_helpers import add_source
from sara.core.tests.helpers import contract_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def user_in(role):
    u = get_user_model().objects.create_user(role.lower())
    u.groups.add(Group.objects.get(name=role))
    return u


def labels(user):
    return [e["label"] for s in registry.menu(user) if s["key"] == "reports" for e in s["entries"]]


def test_reports_menu_comes_from_the_providers(w):
    assert labels(user_in("Coordinator")) == ["Asset lookup", "Asset Register", "Assurance Report", "Defect Report", "Billing Report", "Service summary"]
    assert labels(user_in("Viewer")) == ["Asset lookup", "Asset Register", "Assurance Report", "Defect Report", "Service summary"]
    assert [r["key"] for r in registry.report_menu(user_in("Admin"))] == ["asset_register", "assurance", "defects", "billing", "service_summary"]


def test_hidden_provider_has_no_menu_entry_and_answers_404(w, client, monkeypatch):
    """A provider needing a field role no active Field has is not listed, and its page is a 404 (brief 6.1)."""
    real = registry.report_providers()
    changed = [dict(p, needs={"core": [], "roles": ["no_such_role"]}) if p["key"] == "defects" else p for p in real]
    monkeypatch.setattr(registry, "report_providers", lambda: changed)
    coord = user_in("Coordinator")
    assert "Defect Report" not in labels(coord)
    assert "Defect Report" not in [p["title"] for p in reports_api.available_providers(coord)]
    client.force_login(coord)
    assert client.get(f"/reports/defects/?site={w.site.pk}").status_code == 404
    assert client.get("/reports/defects/?export=xlsx").status_code == 404
    assert client.get("/reports/").status_code == 200


def test_viewer_gets_403_on_billing_and_csv_and_always_customer_view(w, client):
    client.force_login(user_in("Viewer"))
    assert client.get(f"/reports/billing/?round={w.round_id}").status_code == 403
    assert client.get(f"/reports/billing/?round={w.round_id}&export=csv").status_code == 403
    page = client.get(f"/reports/defects/?site={w.site.pk}&view=internal").content
    assert b"View: Customer" in page and b"Material required" not in page


def test_customer_view_and_excel_leave_out_internal_fields(w, client):
    field = Field.objects.create(key="secret_note", label="Secret internal tag", audience="internal", order=900)
    field.applies_to_groups.set(ClassGroup.objects.all())
    add_source(w.site.client_id, "field:secret_note")  # a layout may list an internal field; the customer view hides it
    internal = data.asset_register(w.site.pk)["sections"][0]["columns"]
    customer = data.asset_register(w.site.pk, customer=True)["sections"][0]["columns"]
    assert "Secret internal tag" in internal and "Secret internal tag" not in customer
    sheet = load_workbook(io.BytesIO(workbook_bytes(data.asset_register(w.site.pk, customer=True)))).active
    assert "Secret internal tag" not in {c for row in sheet.iter_rows(values_only=True) for c in row}
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/reports/asset-register/?site={w.site.pk}&view=customer").content
    assert b"Secret internal tag" not in page
    xlsx = client.get(f"/reports/asset-register/?site={w.site.pk}&view=customer&export=xlsx").content
    cells = {c for row in load_workbook(io.BytesIO(xlsx)).active.iter_rows(values_only=True) for c in row}
    assert "Secret internal tag" not in cells
    assert b"Secret internal tag" in client.get(f"/reports/asset-register/?site={w.site.pk}").content


def test_coverage_is_a_dash_when_nothing_is_due(w):
    covered = set(WorkOrderRule.objects.values_list("frequency__code", flat=True))
    free = Frequency.objects.exclude(code__in=covered).first()
    if free is None:
        free = Frequency.objects.create(code="ZZ", name="No rules", order=999) if hasattr(Frequency, "order") else None
    assert free is not None
    rid = rounds_api.plan_round(w.site.pk, contract_for(w.site).pk, "Dash", [free.code], date(2027, 6, 1), date(2027, 6, 30))
    rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    rows = data.assurance(rid)["sections"][0]["rows"]
    assert all(r[2] == 0 and r[7] == "-" for r in rows)


def test_recheck_button_and_view(w, client):
    w.stage([(w.refs[0], dict(GOOD))])
    coord = user_in("Coordinator")
    client.force_login(coord)
    page = client.get(f"/returns/{w.ret}/").content
    assert b"Re-check" in page
    r = client.post(f"/returns/{w.ret}/recheck/")
    assert r.status_code == 302 and r["Location"].endswith("#panel-exceptions")
    assert client.get(f"/returns/{w.ret}/recheck/").status_code == 405
    viewer = user_in("Viewer")
    client.force_login(viewer)
    assert b"Re-check" not in client.get(f"/returns/{w.ret}/").content
    assert client.post(f"/returns/{w.ret}/recheck/").status_code == 403


def test_csv_bom_header_order_and_exported_at_set_once(w, client):
    from sara.modules.billing.models import BillingLine
    from sara.modules.billing.tests.test_lines import approve

    approve(w, [(r, dict(GOOD)) for r in w.refs[:3]])
    client.force_login(user_in("Coordinator"))
    url = f"/reports/billing/?round={w.round_id}&export=csv"
    first = client.get(url)
    body = b"".join(first.streaming_content) if first.streaming else first.content
    assert body.startswith(b"\xef\xbb\xbfcontract_number,client_wo,contractor_wo,asset_ref,")
    rows = body.decode("utf-8-sig").splitlines()[1:]
    header = body.decode("utf-8-sig").splitlines()[0].split(",")
    assert header[header.index("class") + 1] == "sor_code"  # brief 11.20: right after the class column
    keys = [(r.split(",")[1], r.split(",")[3], r.split(",")[header.index("frequency")]) for r in rows]
    assert keys == sorted(keys, key=lambda k: (k[0], k[1], int(k[2].rstrip("M"))))
    stamped = set(BillingLine.objects.filter(round_id=w.round_id).values_list("exported_at", flat=True))
    assert len(stamped) == 1 and None not in stamped
    client.get(url)
    assert set(BillingLine.objects.filter(round_id=w.round_id).values_list("exported_at", flat=True)) == stamped


def test_billing_lines_are_read_only_in_the_admin(w, admin_client):
    from sara.modules.billing.models import BillingLine
    from sara.modules.billing.tests.test_lines import approve

    approve(w, [(w.refs[0], dict(GOOD))])
    pk = BillingLine.objects.first().pk
    assert admin_client.get("/admin/billing/billingline/").status_code == 200
    assert admin_client.get("/admin/billing/billingline/add/").status_code == 403
    assert admin_client.post(f"/admin/billing/billingline/{pk}/delete/", {"post": "yes"}).status_code == 403
    assert admin_client.post(f"/admin/billing/billingline/{pk}/change/", {"total": "1.00"}).status_code == 403
    assert BillingLine.objects.filter(pk=pk).exists()
