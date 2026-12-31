"""Stage 4 fix round: report permissions (brief 13.3) and money with thousands separators (brief 6)."""
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import connection
from django.test import override_settings

from sara.core import registry
from sara.core.models import Frequency
from sara.modules.billing.models import BillingLine
from sara.modules.billing.tests.helpers import GOOD, W
from sara.modules.billing.tests.test_lines import approve
from sara.core.tests.helpers import contract_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def user_with(name, *perms):
    user = get_user_model().objects.create_user(name)
    for perm in perms:
        app, codename = perm.split(".")
        user.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=codename))
    return user


def report_titles(user):
    return [r["label"] for r in registry.report_menu(user)]


def test_assurance_and_defect_reports_require_view_asset(w, client):
    """13.3: Asset Register, Assurance and Defect Report all need core.view_asset, whatever else the user can see."""
    other = user_with("other", "returns.view_roundresult", "core.view_defect")
    client.force_login(other)
    urls = [f"/reports/assurance/?round={w.round_id}", f"/reports/defects/?site={w.site.pk}", "/reports/asset-register/"]
    for url in urls:
        assert client.get(url).status_code == 403, url
        assert client.get(url + ("&" if "?" in url else "?") + "export=xlsx").status_code == 403, url
    assert report_titles(other) == []

    viewer = user_with("seer", "core.view_asset")
    client.force_login(viewer)
    assert client.get(urls[0]).status_code == 200
    assert client.get(urls[1]).status_code == 200
    assert report_titles(viewer) == ["Asset Register", "Assurance Report", "Defect Report", "Service summary"]


def test_providers_declare_view_asset_for_the_three_data_reports():
    perms = {p["key"]: p["perm"] for p in registry.report_providers()}
    assert perms == {"asset_register": "core.view_asset", "assurance": "core.view_asset",
                     "defects": "core.view_asset", "billing": "billing.view_billingline",
                     "service_summary": "core.view_asset"}


def test_billing_page_shows_money_with_thousands_separators_and_csv_stays_plain(w, client):
    approve(w, [(w.refs[0], dict(GOOD))])
    rule = BillingLine.objects.first().work_order_rule
    BillingLine.objects.filter(round_id=w.round_id).delete()
    contract = contract_for(w.site)
    contract.gst_setting = "exclusive"
    contract.save()
    with connection.cursor():
        BillingLine.objects.create(
            kind="lump_sum", round_id=w.round_id, frequency=Frequency.objects.first(), work_order_rule=rule,
            frequency_code="x", unit_price=Decimal("1333.60") - Decimal("0.00"), total=Decimal("1333.60"))
    admin = user_with("boss", "core.view_asset", "billing.view_billingline")
    client.force_login(admin)

    page = client.get(f"/reports/billing/?round={w.round_id}").content.decode()
    totals = page[page.index("Totals"):]
    for label, amount in (("Subtotal", "1,333.60"), ("GST (added)", "133.36"), ("Total", "1,466.96")):
        assert f"<td>{label}</td><td>{amount}</td>" in totals, (label, totals[:400])
    # the line row and the work order subtotal use the separator too, and nothing shows the plain form
    assert page.count("1,333.60") >= 3
    assert "1333.60" not in page

    csv = client.get(f"/reports/billing/?round={w.round_id}&export=csv")
    body = b"".join(csv.streaming_content).decode("utf-8-sig") if csv.streaming else csv.content.decode("utf-8-sig")
    assert "1333.60" in body and "1,333.60" not in body


def test_every_money_value_on_every_report_page_uses_the_separator(w, client):
    """The page renders cells through the same formatter as the Excel page text (excel.cell_text)."""
    from sara.modules.reports import data
    from sara.modules.reports.excel import cell_text

    approve(w, [(w.refs[0], dict(GOOD))])
    report = data.billing(w.round_id)
    assert any(isinstance(v, Decimal) for s in report["sections"] for row in s["rows"] for v in row)
    client.force_login(user_with("boss2", "core.view_asset", "billing.view_billingline"))
    page = client.get(f"/reports/billing/?round={w.round_id}").content.decode()
    for s in report["sections"]:
        for row in s["rows"]:
            for v in row:
                if isinstance(v, Decimal):
                    assert f"<td>{cell_text(v)}</td>" in page


def test_cell_filter_formats_money_dates_and_blanks():
    from datetime import date

    from sara.modules.reports.templatetags.report_cells import cell

    assert cell(Decimal("1000")) == "1,000.00"
    assert cell(Decimal("1234567.5")) == "1,234,567.50"
    assert cell(Decimal("12.3")) == "12.30"
    assert cell(None) == ""
    assert cell(date(2027, 3, 1)) == "2027-03-01"
    assert cell(7) == "7" and cell("Pass") == "Pass"


# -- fix 1: the rebuild hook must never touch the real database ------------------------------------
def test_rebuild_database_refuses_a_database_that_is_not_a_test_database(monkeypatch):
    from sara.core.tests import helpers

    assert helpers.is_test_database()
    monkeypatch.setitem(connection.settings_dict, "NAME", "sara")
    assert not helpers.is_test_database()
    with pytest.raises(RuntimeError, match="not a test database"):
        helpers.rebuild_database()
