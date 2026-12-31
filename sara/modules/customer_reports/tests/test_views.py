"""The fill screen and the links from the report pages (brief 4, 10.9, 10.10)."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports.models import TemplateColumn, TemplateFill

from .helpers import make_template
from .pkg_helpers import build_package

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def user_in(role):
    u = get_user_model().objects.create_user(role.lower())
    u.groups.add(Group.objects.get(name=role))
    return u


@pytest.fixture
def setup():
    site = make_site(make_contract())
    make_asset(site)
    tpl = make_template(client=site.client, kind="asset_register", data=build_package(), first_data_row=5)
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    return site, tpl


def test_fill_screen_lists_only_the_scope_clients_active_templates(client, setup):
    site, tpl = setup
    make_template(kind="asset_register")  # another client's
    make_template(client=site.client, kind="defects", name="Other kind")
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/customer-reports/fill/?kind=asset_register&site={site.pk}").content.decode()
    assert page.count(f"{tpl.name} (version 1)</option>") == 1 and "Other kind" not in page
    tpl.active = False
    tpl.save()
    page = client.get(f"/customer-reports/fill/?kind=asset_register&site={site.pk}").content.decode()
    assert "This client has no active asset register template." in page


def test_fill_downloads_and_the_report_is_shown_afterwards(client, setup):
    site, tpl = setup
    client.force_login(user_in("Coordinator"))
    resp = client.post("/customer-reports/fill/", {"kind": "asset_register", "site": site.pk, "template": tpl.pk})
    assert resp.status_code == 200 and resp["Content-Type"].endswith("spreadsheetml.sheet")
    assert resp["Content-Disposition"].startswith('attachment; filename="')
    assert resp["Content-Disposition"].endswith('.xlsx"')
    assert resp.content[:2] == b"PK" and TemplateFill.objects.count() == 1
    page = client.get("/customer-reports/fill/?report=last").content.decode()
    assert "Fill report" in page and "1 row written" in page and "Every value was written." in page


def test_refusal_is_shown_and_nothing_is_saved(client, setup):
    site, tpl = setup
    client.force_login(user_in("Coordinator"))
    other = make_site(make_contract())
    resp = client.post("/customer-reports/fill/", {"kind": "asset_register", "site": other.pk, "template": tpl.pk})
    assert resp.status_code == 200 and "another client" in resp.content.decode()
    assert not TemplateFill.objects.exists()
    resp = client.post("/customer-reports/fill/", {"kind": "asset_register", "site": site.pk})
    assert "Choose a customer template." in resp.content.decode()


def test_unapproved_round_refusal_text(client):
    from sara.core.models import Round
    site = make_site(make_contract())
    contract = site.client.contracts.first()
    rnd = Round.objects.create(site=site, contract=contract, period_label="P1")
    tpl = make_template(client=site.client, kind="round_handover", data=build_package(), first_data_row=5)
    client.force_login(user_in("Coordinator"))
    resp = client.post("/customer-reports/fill/", {"kind": "round_handover", "round": rnd.pk, "template": tpl.pk})
    assert resp.status_code == 200  # a planned round is not offered, but a posted id is refused with the message
    assert "Round P1 is not approved yet." in resp.content.decode()


def test_viewer_cannot_open_or_fill(client, setup):
    site, tpl = setup
    client.force_login(user_in("Viewer"))
    assert client.get("/customer-reports/fill/").status_code == 403
    assert client.post("/customer-reports/fill/", {"kind": "asset_register", "site": site.pk,
                                                    "template": tpl.pk}).status_code == 403
    assert not TemplateFill.objects.exists()


def test_billing_kind_needs_the_billing_permission(client):
    site = make_site(make_contract())
    tpl = make_template(client=site.client, kind="billing", data=build_package(), first_data_row=5)
    user = get_user_model().objects.create_user("nobill")
    user.groups.add(Group.objects.get(name="Coordinator"))
    from django.contrib.auth.models import Permission
    user.groups.clear()
    user.user_permissions.add(Permission.objects.get(codename="change_customertemplate"))
    client.force_login(user)
    assert client.post("/customer-reports/fill/", {"kind": "billing", "round": 1, "template": tpl.pk}).status_code == 403


def test_report_page_links_to_the_fill_screen_with_its_scope(client, setup):
    site, tpl = setup
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/reports/asset-register/?site={site.pk}&view=customer").content.decode()
    assert f'href="/customer-reports/fill/?site={site.pk}&amp;kind=asset_register"' in page
    client.force_login(user_in("Viewer"))
    page = client.get(f"/reports/asset-register/?site={site.pk}").content.decode()
    assert "Customer template" not in page
