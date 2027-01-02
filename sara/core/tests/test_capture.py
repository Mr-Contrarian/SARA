"""What an asset still needs captured on site: stage 4a9 Part A.1, reshaped by 4a12 Part A (a flagged field has a
rule; the class code's ticks alone list nothing; blank location levels are a site setting). Worked out, never stored."""
import pytest
from django.core.exceptions import ValidationError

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


def _flag(role, rule="every"):
    f = Field.objects.get(role=role, active=True)
    f.capture_on_site, f.capture_rule = True, rule
    f.save()
    return f


def test_class_code_ticks_alone_no_longer_list_an_asset(world):
    site, _, cls = world
    a = make_asset(site, asset_class=cls, location=full_loc(site), values={})
    assert _labels(a) == []  # barcode and serial are required by the class code but no field is flagged
    assert capture.Rules(site.client_id).required_words(a) == ["barcode", "serial"]  # reports' text unchanged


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


def test_flag_for_every_class_ignores_the_class_code(world):
    site, _, cls = world
    model = _flag("model")  # no class code row requires a model
    a = make_asset(site, asset_class=cls, location=full_loc(site), values={"barcode": "B", "serial": "S"})
    assert _labels(a) == [model.label]


def test_flag_only_where_required_follows_the_class_code_row(world):
    site, group, cls = world
    barcode = _flag("barcode", "required")
    other = AssetClass.objects.get_or_create(group=group, name="Cap plain")[0]  # no class code row
    a = make_asset(site, asset_class=cls, location=full_loc(site), values={})
    b = make_asset(site, asset_class=other, location=full_loc(site), values={})
    assert _labels(a) == [barcode.label] and _labels(b) == []
    assert capture.Rules(site.client_id).missing_keys(a) == {barcode.key}
    a.values = {barcode.key: "B1"}
    assert _labels(a) == []
    ClientClassCode.objects.filter(asset_class=cls).update(barcode_required=False)
    a.values = {}
    assert _labels(a) == []  # the tick is gone: not asked for


def test_class_code_on_the_subsystem_row_applies_to_its_classes(world):
    site, group, cls = world
    serial = _flag("serial", "required")
    other = AssetClass.objects.get_or_create(group=group, name="Cap grp")[0]
    ClientClassCode.objects.create(client=site.client, class_group=group, code="GRP", is_group=True,
                                   serial_required=True)
    a = make_asset(site, asset_class=other, location=full_loc(site), values={})
    assert _labels(a) == [serial.label]


def test_only_where_required_needs_a_field_with_a_class_code_role():
    f = Field(key="zz_x", label="Lens", type="text", audience="customer", capture_rule="required")
    with pytest.raises(ValidationError) as e:
        f.full_clean()
    assert "capture_rule" in e.value.message_dict and "role" in e.value.message_dict["capture_rule"][0]
    f.role = "barcode"
    f.key = "zz_bc2"
    f.active = False  # the install already has an active barcode field
    f.full_clean()  # a role the class code rows tick: accepted


def test_blank_levels_are_a_site_setting_off_by_default(world):
    site, _, cls = world
    loc = Location.objects.create(site=site, level1="Block A", level2="", level3="", level4="")
    a = make_asset(site, asset_class=cls, location=loc, values={"barcode": "B", "serial": "S"})
    assert site.capture_blank_levels is False and _labels(a) == []
    assert capture.Rules(site.client_id).missing_keys(a) == set()
    site.capture_blank_levels = True
    names = [n.strip() for n in site.level_names()[1:] if (n or "").strip()]
    assert _labels(a) == names
    assert capture.Rules(site.client_id).missing_keys(a) == {"level2", "level3", "level4"}
    site.level4_name = ""  # a level the site does not use is never asked for
    assert capture.Rules(site.client_id).missing_keys(a) == {"level2", "level3"}
