"""Stage 4b-2 section 2: the Manufacturers screen, merge, rename, Mark reviewed, workbook warning, import."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core import manufacturers
from sara.core.models import Asset, AuditEntry, Manufacturer, ManufacturerAlias
from sara.core.tests.helpers import make_asset, make_site

pytestmark = pytest.mark.django_db
URL = "/setup/manufacturers/"


def login(client, role="Admin"):
    user = get_user_model().objects.create_user(f"m-{role}", password="x")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


def asset_with(make, site=None):
    return make_asset(site=site, values={"description": "x", "manufacturer": make})


def make_of(asset):
    asset.refresh_from_db()
    return asset.values["manufacturer"]


def test_list_shows_make_alias_count_badge_and_filters(client):
    login(client)
    acme = Manufacturer.objects.create(name="Acme", needs_review=True)
    Manufacturer.objects.create(name="Bosch")
    ManufacturerAlias.objects.create(manufacturer=acme, alias="ACME Ltd")
    asset_with("Acme")
    asset_with("acme")
    body = client.get(URL).content.decode()
    assert "Acme" in body and "ACME Ltd" in body and "Needs review" in body and "Bosch" in body
    assert manufacturers.asset_count(acme) == 2
    flagged = client.get(URL, {"review": "yes"}).content.decode()
    assert "Acme" in flagged and "Bosch" not in flagged
    found = client.get(URL, {"q": "ltd"}).content.decode()
    assert "Acme" in found and "Bosch" not in found


def test_add_row(client):
    login(client)
    assert client.post(URL, {"_action": "add", "name": "Hikvision"}).status_code == 302
    assert Manufacturer.objects.filter(name="Hikvision").exists()


def test_mark_reviewed_row_and_bulk(client):
    login(client)
    a = Manufacturer.objects.create(name="A", needs_review=True)
    b = Manufacturer.objects.create(name="B", needs_review=True)
    c = Manufacturer.objects.create(name="C", needs_review=True)
    client.post(URL, {"_action": "review", "ids": [a.pk]})
    client.post(URL, {"_action": "review", "ids": [b.pk, c.pk]})
    assert not Manufacturer.objects.filter(needs_review=True).exists()


def test_merge_with_remember_moves_assets_adds_alias_deletes_source_one_audit_entry(client):
    login(client)
    src = Manufacturer.objects.create(name="Acm")
    dst = Manufacturer.objects.create(name="Acme")
    a1, a2 = asset_with("Acm"), asset_with("acm")
    other = asset_with("Bosch")
    page = client.get(f"{URL}{src.pk}/merge/", {"to": dst.pk}).content.decode()
    assert "<strong>2</strong>" in page and "checked" in page
    before = AuditEntry.objects.count()
    r = client.post(f"{URL}{src.pk}/merge/", {"to": dst.pk, "remember": "on"})
    assert r.status_code == 302
    assert not Manufacturer.objects.filter(pk=src.pk).exists()
    assert make_of(a1) == make_of(a2) == "Acme" and make_of(other) == "Bosch"
    assert ManufacturerAlias.objects.filter(manufacturer=dst, alias="Acm").exists()
    assert AuditEntry.objects.count() == before + 1


def test_merge_without_remember_keeps_no_alias(client):
    login(client)
    src = Manufacturer.objects.create(name="Acm")
    dst = Manufacturer.objects.create(name="Acme")
    a = asset_with("Acm")
    client.post(f"{URL}{src.pk}/merge/", {"to": dst.pk})
    assert make_of(a) == "Acme"
    assert not ManufacturerAlias.objects.filter(alias="Acm").exists()
    assert not Manufacturer.objects.filter(pk=src.pk).exists()


def test_merge_needs_a_target(client):
    login(client)
    src = Manufacturer.objects.create(name="Acm")
    client.post(f"{URL}{src.pk}/merge/", {})
    assert Manufacturer.objects.filter(pk=src.pk).exists()


def test_rename_keeps_alias_updates_assets_and_audits(client):
    login(client)
    m = Manufacturer.objects.create(name="Bosh")
    a = asset_with("Bosh")
    before = AuditEntry.objects.count()
    assert client.post(f"{URL}{m.pk}/rename/", {"name": "Bosch"}).status_code == 302
    m.refresh_from_db()
    assert m.name == "Bosch" and make_of(a) == "Bosch"
    assert ManufacturerAlias.objects.filter(manufacturer=m, alias="Bosh").exists()
    assert AuditEntry.objects.count() == before + 1


def test_rename_refusals(client):
    login(client)
    m = Manufacturer.objects.create(name="Bosh")
    other = Manufacturer.objects.create(name="Acme")
    ManufacturerAlias.objects.create(manufacturer=other, alias="Akme")
    for name in ("", "Bosh", "acme", "Akme"):
        r = client.post(f"{URL}{m.pk}/rename/", {"name": name})
        assert r.status_code == 200
    m.refresh_from_db()
    assert m.name == "Bosh"


def test_roles(client):
    m = Manufacturer.objects.create(name="Bosh", needs_review=True)
    login(client, "Viewer")
    assert client.get(URL).status_code == 200
    assert client.post(f"{URL}{m.pk}/rename/", {"name": "Bosch"}).status_code == 403
    assert client.post(f"{URL}{m.pk}/merge/", {}).status_code == 403
    assert client.post(URL, {"_action": "review", "ids": [m.pk]}).status_code == 403
    m.refresh_from_db()
    assert m.name == "Bosh" and m.needs_review
    client.logout()
    login(client, "Coordinator")
    assert client.post(f"{URL}{m.pk}/rename/", {"name": "Bosch"}).status_code == 302


def test_menu_entry_is_not_admin(client):
    login(client)
    assert 'href="/setup/manufacturers/"' in client.get("/").content.decode()
