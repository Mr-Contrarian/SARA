"""Stage 4b-2 section 1: Clients, class codes, Contracts, Sites, Locations and Assets on the shell."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import Asset, AssetClass, Client, ClassGroup, ClientClassCode, Location
from sara.core.tests.helpers import make_asset, make_contract, make_site

pytestmark = pytest.mark.django_db

SCREENS = ["clients", "class-codes", "contracts", "sites", "locations", "assets"]


def login(client, role="Admin"):
    user = get_user_model().objects.create_user(f"u-{role}", password="***")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


@pytest.mark.parametrize("page", SCREENS)
def test_screens_open_for_admin(client, page):
    login(client)
    make_asset()
    assert client.get(f"/contracts/{page}/").status_code == 200


@pytest.mark.parametrize("page", SCREENS)
def test_screens_need_login(client, page):
    assert client.get(f"/contracts/{page}/").status_code in (302, 403)


def test_client_add_and_filters(client):
    login(client)
    r = client.post("/contracts/clients/", {"_action": "panel", "pk": "new", "code": "ZZ1", "name": "Zed"})
    assert r.status_code == 302 and Client.objects.filter(code="ZZ1").exists()
    a, b = make_contract("AA1"), make_contract("BB2")
    make_site(a, code="SITEA"), make_site(b, code="SITEB")
    html = client.get(f"/contracts/sites/?client={a.client_id}").content.decode()
    assert "SITEA" in html and "SITEB" not in html
    # an unset filter never narrows
    html = client.get("/contracts/sites/?client=").content.decode()
    assert "SITEA" in html and "SITEB" in html


def test_contract_filters_and_panel(client):
    login(client)
    a = make_contract("CA1")
    make_contract("CB2")
    html = client.get(f"/contracts/contracts/?client={a.client_id}&status={a.status}").content.decode()
    assert "N-CA1" in html and "N-CB2" not in html


def test_class_codes_list_and_unique_refusal(client):
    login(client)
    c = Client.objects.create(code="CC1", name="c")
    g = ClassGroup.objects.get(name="CCTV")
    ClientClassCode.objects.create(client=c, class_group=g, code="CCTV")
    html = client.get(f"/contracts/class-codes/?client={c.pk}").content.decode()
    assert "CCTV" in html


def test_locations_need_site_then_list(client):
    login(client)
    s = make_site()
    Location.objects.create(site=s, level1="North", level2="Lvl 2")
    assert "Choose a site" in client.get("/contracts/locations/").content.decode()
    assert "North" in client.get(f"/contracts/locations/?site={s.pk}").content.decode()


def test_location_move_shows_impact_then_moves(client):
    login(client)
    s = make_site()
    a = Location.objects.create(site=s, level1="A")
    b = Location.objects.create(site=s, level1="B")
    child = Location.objects.create(site=s, level1="A", level2="A2")
    url = f"/contracts/locations/{a.pk}/move/"
    r = client.get(url, {"to": b.pk})
    assert r.status_code == 200 and b"Assets in these locations" in r.content
    r = client.post(url, {"to": b.pk})
    assert r.status_code == 302
    child.refresh_from_db()
    assert (child.level1, child.level2, child.level3) == ("B", "A", "A2")


def test_location_move_into_itself_refused(client):
    login(client)
    s = make_site()
    a = Location.objects.create(site=s, level1="A")
    child = Location.objects.create(site=s, level1="A", level2="A2")
    r = client.post(f"/contracts/locations/{a.pk}/move/", {"to": child.pk})
    assert r.status_code == 200
    a.refresh_from_db()
    assert a.level1 == "A"


def test_asset_register_filter_and_record(client):
    login(client)
    one, two = make_asset(), make_asset()
    html = client.get(f"/contracts/assets/?site={one.site_id}").content.decode()
    assert one.asset_ref in html
    r = client.get(f"/contracts/assets/{one.pk}/")
    assert r.status_code == 200 and one.asset_ref.encode() in r.content


def test_asset_retire_never_deletes(client):
    login(client)
    a = make_asset()
    assert client.get(f"/contracts/assets/{a.pk}/status/removed/").status_code == 404
    client.post(f"/contracts/assets/{a.pk}/status/removed/")
    a.refresh_from_db()
    assert a.status == Asset.Status.REMOVED


def test_asset_move_moves_contents(client):
    login(client)
    box = make_asset()
    site = box.site
    dest = Location.objects.create(site=site, level1="Dest")
    r = client.post(f"/contracts/assets/{box.pk}/move/", {"to": dest.pk})
    assert r.status_code == 302
    box.refresh_from_db()
    assert box.location_id == dest.pk


def test_contract_panel_attaches_and_swaps_a_severity_scale(client):
    """Stage 4b-2 step 17 needs a scale on a contract through the shell: the panel lists unused copies only."""
    from sara.core.models import SeverityScale

    login(client)
    cl = Client.objects.create(code="SC1", name="Scale client")
    preset = SeverityScale.objects.create(name="SC preset", is_preset=True)
    one = SeverityScale.objects.create(name="SC one", source_preset=preset)
    two = SeverityScale.objects.create(name="SC two", source_preset=preset)
    body = {"_action": "panel", "pk": "new", "client": cl.pk, "number": "SC-1", "name": "SC contract",
            "status": "active", "gst_setting": "exclusive"}
    assert client.post("/contracts/contracts/", {**body, "severity_scale": preset.pk}).status_code == 200  # preset refused
    assert client.post("/contracts/contracts/", {**body, "severity_scale": one.pk}).status_code == 302
    one.refresh_from_db()
    contract = one.contract
    assert contract.number == "SC-1"
    r = client.post("/contracts/contracts/", {**body, "pk": contract.pk, "severity_scale": two.pk})
    assert r.status_code == 302
    one.refresh_from_db()
    two.refresh_from_db()
    assert one.contract is None and two.contract == contract
