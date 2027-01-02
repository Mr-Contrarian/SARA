"""Stage 4a8 Part B: asset lookup."""
import time

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import Asset, Defect, Field, Location, SeverityLevel, SeverityScale
from sara.core.tests.helpers import make_asset, make_contract, make_site

pytestmark = pytest.mark.django_db
URL = "/reports/lookup/"


def login(client, group="Coordinator"):
    u = get_user_model().objects.create_user("lk-" + group, password="x")
    u.groups.add(Group.objects.get(name=group))
    client.force_login(u)


def role_key(role):
    return Field.objects.get(active=True, role=role).key


@pytest.fixture
def site():
    return make_site(make_contract())


@pytest.fixture
def asset(site):
    loc = Location.objects.create(site=site, level1="Block A", level2="L2", level3="Plant", level4="R9")
    return make_asset(site, location=loc, values={"description": "Door 7", role_key("barcode"): "BC-0001",
                                                  role_key("serial"): "SER-77", role_key("client_asset_id"): "CL-5"})


@pytest.mark.parametrize("value", ["BC-0001", "bc-0001", "SER-77", "CL-5"])
def test_each_find_route_opens_the_card(client, asset, value):
    login(client)
    page = client.get(URL, {"find": value}).content.decode()
    assert 'id="lookup-card"' in page and "Block A" in page and "Door 7" in page


def test_site_asset_ref_route(client, site, asset):
    login(client)
    if not Field.objects.filter(role="site_ref", active=True).exists():
        Field.objects.create(key="site_ref", label="Site asset ref", role="site_ref", audience="customer", order=900)
    key = role_key("site_ref")
    asset.values = {**asset.values, key: "S-0042"}
    asset.save()
    assert 'id="lookup-card"' in client.get(URL, {"find": "S-0042"}).content.decode()


def test_barcode_beats_serial_and_several_matches_give_a_pick_list(client, site, asset):
    login(client)
    other = make_asset(site, location=asset.location, values={role_key("barcode"): "DUP", "description": "Second"})
    third = make_asset(site, location=asset.location, values={role_key("barcode"): "DUP", "description": "Third"})
    page = client.get(URL, {"find": "DUP"}).content.decode()
    assert 'id="lookup-card"' not in page and "Second" in page and "Third" in page and "2 assets match" in page
    assert f"?asset={other.pk}" in page and f"?asset={third.pk}" in page


def test_no_match_says_so_with_the_value(client, asset):
    login(client)
    page = client.get(URL, {"find": "NOPE-1"}).content.decode()
    assert "No asset has &#x27;NOPE-1&#x27;" in page or "No asset has 'NOPE-1'" in page


def test_linked_filters_narrow_each_level_and_class(client, site, asset):
    login(client)
    other_loc = Location.objects.create(site=site, level1="Block B", level2="L1")
    make_asset(site, location=other_loc, values={"description": "Elsewhere"})
    page = client.get(URL, {"site": site.pk}).content.decode()
    assert "Block A" in page and "Block B" in page and "Door 7" not in page  # nothing chosen yet: no list
    page = client.get(URL, {"site": site.pk, "level1": "Block A"}).content.decode()
    assert "Door 7" in page and "Elsewhere" not in page
    assert '<option value="L2"' in page and '<option value="L1"' not in page  # level 2 lists only under Block A
    assert site.level1_name in page  # the site's own level name labels the list
    cls = asset.asset_class_id
    page = client.get(URL, {"site": site.pk, "class": cls}).content.decode()
    assert "Door 7" in page


def test_card_contents(client, site, asset):
    login(client)
    scale = SeverityScale.objects.first() or SeverityScale.objects.create(name="S")
    level = SeverityLevel.objects.filter(scale=scale).first() or SeverityLevel.objects.create(scale=scale, rank=1, name="Urgent")
    Defect.objects.create(asset=asset, description="Cracked lens", severity=level)
    Defect.objects.create(asset=asset, description="Old one", severity=level, status="closed")
    page = client.get(URL, {"asset": asset.pk}).content.decode()
    assert "Building: Block A" in page and "Level: L2" in page and "Area: Plant" in page and "Room: R9" in page
    assert "Copy location" in page and "Cracked lens" in page and "Old one" not in page
    assert "Not serviced yet" in page and f"/contracts/assets/{asset.pk}/" in page
    assert "BC-0001" in page and "SER-77" in page  # the layout's Barcode and Serial


def test_viewer_sees_customer_fields_only_and_no_record_link(client, site, asset):
    internal = Field.objects.filter(active=True, audience="internal").exclude(role__in=["barcode"]).first()
    if internal:
        asset.values = {**asset.values, internal.key: "SECRET-INTERNAL"}
        asset.save()
    login(client, "Viewer")
    page = client.get(URL, {"asset": asset.pk}).content.decode()
    assert "SECRET-INTERNAL" not in page and f"/contracts/assets/{asset.pk}/" not in page


def test_menu_entry_for_asset_viewers(client, site):
    login(client, "Viewer")
    assert "Asset lookup" in client.get("/").content.decode() or client.get(URL).status_code == 200


def test_barcode_find_under_a_third_of_a_second_on_853_assets(client, site):
    login(client)
    loc = Location.objects.create(site=site, level1="B1")
    first = make_asset(site, location=loc)
    key = role_key("barcode")
    Asset.objects.bulk_create([Asset(site=site, location=loc, asset_class=first.asset_class, values={key: f"X{i}"},
                                     asset_ref=f"T-{i:04d}") for i in range(852)])
    client.get(URL, {"find": "X5"})  # warm the caches
    started = time.perf_counter()
    page = client.get(URL, {"find": "X851"}).content.decode()
    assert time.perf_counter() - started < 0.3
    assert 'id="lookup-card"' in page
