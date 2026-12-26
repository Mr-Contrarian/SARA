"""Stage 3b-3 section 6: the Assets list filters by location level (brief 9.7)."""
import re

import pytest
from django.contrib.auth import get_user_model

from sara.core.models import Location

from .helpers import make_asset, make_site

pytestmark = pytest.mark.django_db
URL = "/admin/core/asset/"


@pytest.fixture
def admin(client):
    user = get_user_model().objects.create_superuser("boss", "b@example.test", "pw-for-tests-1")
    client.force_login(user)
    return client


@pytest.fixture
def site():
    s = make_site()
    s.level1_name, s.level2_name, s.level3_name, s.level4_name = "Building", "Floor", "Room", ""
    s.save()
    return s


def at(site, *levels, desc="x", **kw):
    padded = list(levels) + [""] * (4 - len(levels))
    loc = Location.objects.get_or_create(site=site, level1=padded[0], level2=padded[1], level3=padded[2], level4=padded[3])[0]
    return make_asset(site=site, location=loc, values={"description": desc, **kw.pop("values", {})}, **kw)


def test_filters_hidden_with_no_site_and_unused_level_hidden(admin, site):
    at(site, "A", "G", "R1")
    page = admin.get(URL).content.decode()
    assert "By Building" not in page and "By Floor" not in page
    page = admin.get(URL, {"site__id__exact": site.pk}).content.decode()
    assert "By Building" in page and "By Floor" in page and "By Room" in page
    assert "By Level 4" not in page  # level 4 has no name on this site
    # level params without a site do nothing
    a = at(site, "A", "G", "R1", desc="keepme")
    page = admin.get(URL, {"level1": "ZZZ"}).content.decode()
    assert a.asset_ref in page


def test_values_are_narrowed_by_site_and_higher_levels(admin, site):
    other = make_site()
    other.level1_name = "Zone"
    other.save()
    at(site, "A", "G", "R1")
    at(site, "A", "1", "R2")
    at(site, "B", "G", "R3")
    at(other, "OtherZone")
    page = admin.get(URL, {"site__id__exact": site.pk}).content.decode()
    assert "OtherZone" not in page
    page = admin.get(URL, {"site__id__exact": site.pk, "level1": "A"}).content.decode()
    assert "level2=G" in page and "level2=1" in page
    assert "level1=B&" not in page.split("By Floor")[1]  # the Floor list is only A's floors
    page = admin.get(URL, {"site__id__exact": site.pk, "level1": "B"}).content.decode()
    floor = page.split("By Floor")[1].split("By Room")[0]
    assert "level2=G" in floor and "level2=1" not in floor
    # choosing a higher level clears the lower ones in its links
    link = re.search(r'href="([^"]*level1=A[^"]*)"', admin.get(URL, {"site__id__exact": site.pk, "level1": "B", "level2": "G"}).content.decode()).group(1)
    assert "level2" not in link and "level3" not in link


def test_filter_narrows_the_list(admin, site):
    a = at(site, "A", "G", "R1")
    b = at(site, "A", "1", "R2")
    c = at(site, "B", "G", "R3")
    page = admin.get(URL, {"site__id__exact": site.pk, "level1": "A"}).content.decode()
    assert a.asset_ref in page and b.asset_ref in page and c.asset_ref not in page
    page = admin.get(URL, {"site__id__exact": site.pk, "level1": "A", "level2": "G"}).content.decode()
    assert a.asset_ref in page and b.asset_ref not in page
    page = admin.get(URL, {"site__id__exact": site.pk, "level1": "A", "level2": "G", "level3": "R1"}).content.decode()
    assert a.asset_ref in page and c.asset_ref not in page


def test_list_shows_full_path_and_search_covers_levels_and_barcode(admin, site):
    a = at(site, "Block A", "Ground", "Main", values={"barcode": "BC-12345"})
    b = at(site, "Block B", desc="Plain")
    page = admin.get(URL, {"site__id__exact": site.pk}).content.decode()
    assert "Block A / Ground / Main" in page
    for term, want, not_want in (("Ground", a, b), ("Block B", b, a), ("BC-1234", a, b), (a.asset_ref, a, b), ("Plain", b, a)):
        got = admin.get(URL, {"q": term}).content.decode()
        assert want.asset_ref in got, term
        assert not_want.asset_ref not in got, term
