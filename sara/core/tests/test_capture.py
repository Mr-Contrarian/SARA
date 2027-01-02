"""Stage 4a9 Part A.1: what an asset still needs captured on site (rules a, b, c), worked out never stored."""
import pytest

from sara.core import capture
from sara.core.models import AssetClass, ClassGroup, ClientClassCode, Field, Location
from sara.core.tests.helpers import make_asset, make_contract, make_site

pytestmark = pytest.mark.django_db


@pytest.fixture
def world():
    site = make_site(make_contract())
    group = ClassGroup.objects.get(name="CCTV")
    cls = AssetClass.objects.get_or_create(group=group, name="Cap cam")[0]
    ClientClassCode.objects.create(client=site.client, asset_class=cls, code="CC", serial_required=True,
                                   barcode_required=True)
    return site, group, cls


def full_loc(site):
    return Location.objects.get_or_create(site=site, level1="B", level2="L", level3="A", level4="R")[0]


def _labels(asset):
    return capture.Rules(asset.site.client_id).missing(asset)


def test_rule_a_required_details_by_label(world):
    site, _, cls = world
    a = make_asset(site, asset_class=cls, location=full_loc(site), values={"barcode": "B1"})
    assert _labels(a) == [Field.objects.get(role="serial").label]
    a.values = {"barcode": "B1", "serial": "S1"}
    assert _labels(a) == []
    a.values = {"barcode": " ", "serial": ""}
    assert set(_labels(a)) == {Field.objects.get(role="barcode").label, Field.objects.get(role="serial").label}


def test_rule_b_flagged_field_only_where_it_applies(world):
    site, group, cls = world
    f = Field.objects.create(key="zz_cap", label="Lens size", type="text", audience="customer", capture_on_site=True)
    other = AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="Access Control"), name="Cap rdr")[0]
    f.applies_to_classes.add(cls)
    a = make_asset(site, asset_class=cls, location=full_loc(site), values={"barcode": "B", "serial": "S"})
    b = make_asset(site, asset_class=other, location=full_loc(site))
    assert _labels(a) == ["Lens size"] and _labels(b) == []
    f.capture_on_site = False
    f.save()
    assert _labels(a) == []
    f.capture_on_site = True
    f.save()
    a.values = {"barcode": "B", "serial": "S", "zz_cap": "6mm"}
    assert _labels(a) == []


def test_rule_c_blank_level_where_site_uses_it(world):
    site, _, cls = world
    site.level_names()  # the shipped default names all four levels
    loc = Location.objects.create(site=site, level1="Block A", level2="", level3="", level4="")
    a = make_asset(site, asset_class=cls, location=loc, values={"barcode": "B", "serial": "S"})
    names = [n for n in site.level_names()]
    assert _labels(a) == [n.strip() for n in names[1:] if (n or "").strip()]
    site.level4_name = ""
    site.level3_name = ""
    site.level2_name = ""
    assert _labels(a) == []


def test_missing_keys_match_the_labels(world):
    site, _, cls = world
    a = make_asset(site, asset_class=cls, values={})
    keys = capture.Rules(site.client_id).missing_keys(a)
    assert {Field.objects.get(role="serial").key, Field.objects.get(role="barcode").key} <= keys
