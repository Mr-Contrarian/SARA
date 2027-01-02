"""Stage 4a5-2 section 6: asset register filters (class, make, model, barcode, find), page and customer fill."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core import asset_filters
from sara.core.models import AssetClass, ClassGroup
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.reports import data
from tests.layout_helpers import add_source, index_of

pytestmark = pytest.mark.django_db


@pytest.fixture
def site():
    site = make_site(make_contract())
    group = ClassGroup.objects.get(name="CCTV")
    cam = AssetClass.objects.get_or_create(group=group, name="Cam")[0]
    lens = AssetClass.objects.get_or_create(group=group, name="Lens")[0]
    site.a = make_asset(site, asset_class=cam, values={"manufacturer": "Axis Comms", "model": "P3245", "barcode": "B1",
                                                       "serial": "SN-100", "description": "Lobby"})
    site.b = make_asset(site, asset_class=cam, values={"manufacturer": "Bosch", "model": "Dinion", "description": "Dock"})
    site.c = make_asset(site, asset_class=lens, values={"manufacturer": "axis", "barcode": "  "})
    site.cam, site.lens = cam, lens
    return site


def refs(report):
    i = index_of(report, "Asset ref")
    return {r[i] for r in report["sections"][0]["rows"]}


def test_parse_keeps_only_set_filters_and_ignores_junk():
    assert asset_filters.parse({}) == {}
    assert asset_filters.parse({"class": "x", "barcode": "maybe", "make": " Axis "}) == {"make": "Axis"}
    assert asset_filters.parse({"class": "4", "barcode": "blank", "q": "z"}) == {
        "class_id": 4, "barcode": "blank", "q": "z"}


def test_filters_combine_case_blind_substring(site):
    add_source(site.client_id, "asset_ref")
    run = lambda **f: refs(data.asset_register(site.pk, admin=True, asset_filters=asset_filters.parse(f)))
    assert run() == {site.a.asset_ref, site.b.asset_ref, site.c.asset_ref}
    assert run(make="AXIS") == {site.a.asset_ref, site.c.asset_ref}
    assert run(make="axis", **{"class": site.cam.pk}) == {site.a.asset_ref}
    assert run(model="dini") == {site.b.asset_ref}
    assert run(barcode="has") == {site.a.asset_ref}
    assert run(barcode="blank") == {site.b.asset_ref, site.c.asset_ref}  # whitespace is blank
    assert run(q="sn-100") == {site.a.asset_ref}
    assert run(q="dock") == {site.b.asset_ref}
    assert run(q=site.c.asset_ref.lower()) == {site.c.asset_ref}
    assert run(make="bosch", barcode="has") == set()


def test_class_choices_follow_the_chosen_group(site):
    names = [label for _v, label in asset_filters.class_choices()]
    assert "CCTV / Cam" in names and "CCTV / Lens" in names
    assert asset_filters.class_choices(ClassGroup.objects.get(name="CCTV").pk)
    assert [label for _v, label in asset_filters.class_choices(10**9)] == names  # unknown group: all


def test_report_page_filters_and_passes_them_to_the_fill_link(client, site):
    u = get_user_model().objects.create_user("coord")
    u.groups.add(Group.objects.get(name="Admin"))  # the internal asset ref is for Admins
    add_source(site.client_id, "asset_ref")
    client.force_login(u)
    page = client.get(f"/reports/asset-register/?site={site.pk}&make=bosch&barcode=blank").content.decode()
    assert site.b.asset_ref in page and site.a.asset_ref not in page
    assert 'name="make"' in page and 'name="q"' in page and "make=bosch" in page
