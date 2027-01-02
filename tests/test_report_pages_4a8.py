"""Stage 4a8 A5: report pages read the client's layout: layout selector, paging, PDF export, sticky scroll box."""
import io

import pytest
from django.contrib.auth import get_user_model

from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports import api as layouts
from sara.modules.reports import data, views
from tests.layout_helpers import add_source

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client):
    u = get_user_model().objects.create_superuser("rep-admin", password="x")
    client.force_login(u)
    return client


@pytest.fixture
def site():
    return make_site(make_contract())


def test_layout_selector_appears_with_a_saved_layout_and_picks_it(admin_client, site):
    make_asset(site, values={"description": "Lobby", "manufacturer": "Axis"})
    url = f"/reports/asset-register/?site={site.pk}"
    assert 'name="layout"' not in admin_client.get(url).content.decode()
    default = layouts.report_layout(site.client_id, "asset_register")
    copy = layouts.save_as_new(default.pk, "Mine")
    page = admin_client.get(url).content.decode()
    assert 'name="layout"' in page and "Mine" in page
    add_source(site.client_id, "asset_ref")  # on the default only
    chosen = data.asset_register(site.pk, layout_id=copy.pk, admin=True)["sections"][0]["columns"]
    assert "Asset ref" not in chosen
    assert "Asset ref" in data.asset_register(site.pk, admin=True)["sections"][0]["columns"]


def test_screen_pages_at_100_rows_and_exports_carry_every_row(admin_client, site):
    for i in range(130):
        make_asset(site, values={"description": f"d{i}"})
    url = f"/reports/asset-register/?site={site.pk}"
    page = admin_client.get(url).content.decode()
    assert page.count("<tr") == 100 + 1 and "Page 1 of 2" in page and "report-scroll" in page
    assert admin_client.get(url + "&page=2").content.decode().count("<tr") == 30 + 1
    xlsx = admin_client.get(url + "&export=xlsx")
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(xlsx.content)).active
    assert ws.max_row >= 130


def test_pdf_export_of_a_layout_report(admin_client, site):
    make_asset(site)
    resp = admin_client.get(f"/reports/asset-register/?site={site.pk}&export=pdf")
    assert resp.status_code == 200 and resp["Content-Type"] == "application/pdf" and resp.content[:4] == b"%PDF"
    assert views.LAYOUT_REPORTS


def test_billing_has_no_pdf_and_no_layout(admin_client):
    resp = admin_client.get("/reports/billing/")
    assert "Export to PDF" not in resp.content.decode()


def test_layouts_travel_in_the_client_package_and_come_back_the_same(settings, tmp_path):
    from sara.core.packages import CLIENT
    from sara.modules.customer_reports.models import CustomerTemplate
    from sara.modules.packages import engine
    from sara.modules.packages import format as fmt

    settings.MEDIA_ROOT = tmp_path / "media"
    site = make_site(make_contract())
    client = site.client
    default = layouts.report_layout(client.pk, "asset_register")
    copy = layouts.save_as_new(default.pk, "Mine")
    copy.sort = [{"source": "class", "desc": True}]
    copy.group_by = "class"
    copy.save()
    keys = ["clients", "customer_templates"]
    build = lambda: fmt.read(engine.build(keys, name="c", layer=CLIENT, scope={"client": client.code}))
    first = build()
    rows = {r["name"]: r for r in first.sections["customer_templates"]}
    assert rows["Mine"]["layout_report"] == "asset_register" and rows["Mine"]["group_by"] == "class"
    assert rows["Mine"]["file"] == "" and not first.files
    CustomerTemplate.objects.filter(client=client).delete()
    engine.apply(first)
    back = CustomerTemplate.objects.get(client=client, name="Mine")
    assert back.sort == [{"source": "class", "desc": True}] and back.group_by == "class" and not back.is_default
    assert build().sections == first.sections
    shown = next(s for s in engine.preview(first) if s["key"] == "customer_templates")
    assert (shown["new"], shown["clash"]) == (0, 0) and shown["same"] == len(rows)


def test_asset_register_of_853_assets_is_fast_and_within_a_query_budget(site, django_assert_max_num_queries):
    import time
    from sara.core.models import Asset, Location

    loc = Location.objects.get_or_create(site=site, level1="B1")[0]
    first = make_asset(site, location=loc)
    Asset.objects.bulk_create([Asset(site=site, location=loc, asset_class=first.asset_class,
                                     values={"description": f"d{i}"}, asset_ref=f"T-{i:04d}") for i in range(852)])
    started = time.perf_counter()
    with django_assert_max_num_queries(101):  # measured 96 (4a11 D2)
        report = data.asset_register(site.pk)
    from tests.timing import limit
    assert time.perf_counter() - started < limit(1.0)
    assert len(report["sections"][0]["rows"]) == 853


def test_query_count_does_not_grow_with_assets(site):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from sara.core.models import Asset, Location

    loc = Location.objects.get_or_create(site=site, level1="B1")[0]
    first = make_asset(site, location=loc)

    def count():
        with CaptureQueriesContext(connection) as ctx:
            data.asset_register(site.pk)
        return len(ctx)

    small = count()
    Asset.objects.bulk_create([Asset(site=site, location=loc, asset_class=first.asset_class, values={"description": "d"},
                                     asset_ref=f"T-{i:04d}") for i in range(200)])
    assert count() - small <= 2, (small, count())
