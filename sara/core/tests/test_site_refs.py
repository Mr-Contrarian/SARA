"""Stage 4a5-1 section 1: the site asset ref field, the site prefix and counter, per-site uniqueness."""
import pytest
from django.core.exceptions import ValidationError

from sara.core.assets import create_asset
from sara.core.fields import ValueCleaner, clean_values
from sara.core.models import Asset, AssetClass, ClassGroup, Field, Location

from .helpers import make_asset, make_site

pytestmark = pytest.mark.django_db


def site_ref_field(**kw):
    kw.setdefault("key", "site_ref")
    return Field.objects.create(label="Site asset ref", type="text", role="site_ref", audience="customer", **kw)


def cam():
    return AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="CCTV"), name="Ref camera")[0]


def test_only_one_field_can_be_the_site_ref():
    site_ref_field()
    other = Field(key="other_ref", label="Other", type="text", role="site_ref", audience="customer")
    with pytest.raises(ValidationError, match="Only one field can be the site asset ref."):
        other.full_clean()
    other.active = False  # a retired second one is allowed
    other.full_clean()


def test_site_ref_must_be_text_for_every_class():
    num = Field(key="n_ref", label="N", type="number", role="site_ref", audience="customer")
    with pytest.raises(ValidationError, match="The site asset ref must be a text field for every class."):
        num.full_clean()
    fld = site_ref_field()
    fld.applies_to_groups.add(ClassGroup.objects.get(name="CCTV"))
    with pytest.raises(ValidationError, match="must be a text field for every class"):
        fld.full_clean()


def test_site_defaults():
    site = make_site()
    assert site.ref_prefix == "" and site.next_ref_number == 1
    site.next_ref_number = 0
    with pytest.raises(ValidationError):
        site.full_clean()


def test_new_asset_takes_prefix_and_number_and_counter_moves():
    site_ref_field()
    site = make_site()
    site.ref_prefix = "DS"
    site.save()
    loc = Location.objects.create(site=site, level1="B1")
    a = create_asset(site.pk, loc.pk, cam().pk, {"description": "One"})
    b = create_asset(site.pk, loc.pk, cam().pk, {"description": "Two"})
    assert a.values["site_ref"] == "DS1" and b.values["site_ref"] == "DS2"
    site.refresh_from_db()
    assert site.next_ref_number == 3
    assert a.value("site_ref") == "DS1"


def test_typed_ref_is_kept_and_counter_is_not_touched():
    site_ref_field()
    site = make_site()
    site.ref_prefix = "DS"
    site.save()
    loc = Location.objects.create(site=site, level1="B1")
    a = create_asset(site.pk, loc.pk, cam().pk, {"site_ref": "ZZ-9"})
    assert a.values["site_ref"] == "ZZ-9"
    site.refresh_from_db()
    assert site.next_ref_number == 1


def test_no_prefix_stays_blank_and_no_field_stays_blank():
    site = make_site()
    loc = Location.objects.create(site=site, level1="B1")
    assert "site_ref" not in create_asset(site.pk, loc.pk, cam().pk, {}).values
    site_ref_field()
    assert "site_ref" not in create_asset(site.pk, loc.pk, cam().pk, {}).values  # site has no prefix
    site.ref_prefix = "DS"
    site.save()
    other = make_site()  # a site without a prefix
    assert "site_ref" not in make_asset(other).values


def test_a_hand_typed_ref_is_skipped_when_numbering():
    site_ref_field()
    site = make_site()
    site.ref_prefix = "DS"
    site.save()
    loc = Location.objects.create(site=site, level1="B1")
    create_asset(site.pk, loc.pk, cam().pk, {"site_ref": "ds1"})
    nxt = create_asset(site.pk, loc.pk, cam().pk, {})
    assert nxt.values["site_ref"] == "DS2"


def test_unique_per_site_among_active_assets_with_the_message():
    site_ref_field()
    s1, s2 = make_site(), make_site()
    first = make_asset(s1, values={"site_ref": "X1"})
    with pytest.raises(ValidationError) as exc:
        clean_values(first.asset_class, {"site_ref": "x1"}, client_id=s1.client_id, site_id=s1.pk)
    assert f"Site asset ref x1 is already on {first.asset_ref}." in exc.value.messages
    # the asset itself, another site, and a removed asset do not clash
    assert clean_values(first.asset_class, {"site_ref": "X1"}, client_id=s1.client_id, asset_id=first.pk,
                        site_id=s1.pk) == {"site_ref": "X1"}
    assert clean_values(first.asset_class, {"site_ref": "X1"}, client_id=s2.client_id, site_id=s2.pk)
    first.status = "removed"
    first.save()
    assert clean_values(first.asset_class, {"site_ref": "X1"}, client_id=s1.client_id, site_id=s1.pk)


def test_unique_check_in_bulk_mode_reads_the_site_once(django_assert_num_queries):
    site_ref_field()
    site = make_site()
    held = make_asset(site, values={"site_ref": "B7"})
    cleaner = ValueCleaner(client_id=site.client_id, bulk=True, site_id=site.pk)
    with pytest.raises(ValidationError, match=f"Site asset ref b7 is already on {held.asset_ref}"):
        cleaner.clean(held.asset_class, {"site_ref": "b7"})
    with django_assert_num_queries(0):  # cached
        for i in range(20):
            cleaner.clean(held.asset_class, {"site_ref": f"N{i}"})


def test_model_clean_applies_the_site_rule():
    site_ref_field()
    site = make_site()
    a = make_asset(site, values={"site_ref": "Q1"})
    dup = Asset(site=site, location=a.location, asset_class=a.asset_class, values={"site_ref": "q1"})
    with pytest.raises(ValidationError, match="Site asset ref q1 is already on"):
        dup.full_clean()
