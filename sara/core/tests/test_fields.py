from sara.core.tests.helpers import contract_for  # noqa: E402
from datetime import datetime, timezone

import pytest
from django.core.exceptions import ValidationError

from sara.core.fields import clean_values, field_for_role, fields_for_class
from sara.core.models import (
    Asset, AssetClass, ClassGroup, Field, Location, Manufacturer, ManufacturerAlias, ValueList, ValueListGroup, ValueListItem,
)

from .helpers import make_asset, make_contract, make_site

pytestmark = pytest.mark.django_db


def cls(name="Cam", group="CCTV", **kw):
    return AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name=group), name=name, defaults=kw)[0]


def new_field(key, type_="text", **kw):
    return Field.objects.create(key=key, label=key.title(), type=type_, **{"audience": "customer", **kw})


def problems(c, values, **kw):
    kw.setdefault("client_id", make_contract().client_id)
    with pytest.raises(ValidationError) as err:
        clean_values(c, values, **kw)
    return err.value.messages


# -- class tree ------------------------------------------------------------------------------


def test_tree_helpers():
    root = ClassGroup.objects.get(name="CCTV")
    mid = ClassGroup.objects.create(name="Cameras", parent=root)
    leaf = ClassGroup.objects.create(name="Domes", parent=mid)
    assert leaf.root == root and root.root == root
    assert [g.name for g in leaf.ancestors()] == ["CCTV", "Cameras"]
    assert root.descendant_ids() == {mid.pk, leaf.pk}
    assert leaf.path() == "CCTV / Cameras / Domes"


def test_tree_loops_refused():
    a = ClassGroup.objects.create(name="LoopA")
    b = ClassGroup.objects.create(name="LoopB", parent=a)
    a.parent = b
    with pytest.raises(ValidationError, match="loop"):
        a.full_clean()
    a.parent = a
    with pytest.raises(ValidationError, match="loop"):
        a.full_clean()


def test_class_subsystem_is_root_group():
    root = ClassGroup.objects.get(name="CCTV")
    sub = ClassGroup.objects.create(name="Sub", parent=root)
    assert AssetClass.objects.create(group=sub, name="Deep").subsystem == root


# -- locations and sites ---------------------------------------------------------------------


def test_location_gap_refused_and_path():
    site = make_site()
    with pytest.raises(ValidationError, match="no gaps"):
        Location(site=site, level1="A", level3="C").full_clean()
    loc = Location(site=site, level1="A", level2="B")
    loc.full_clean()
    assert loc.path() == ("A", "B") and str(loc) == "A / B"


def test_site_level_names():
    site = make_site()
    assert site.level_names()[0] == "Building"
    site.level1_name = " "
    with pytest.raises(ValidationError):
        site.full_clean()


# -- value lists -----------------------------------------------------------------------------


def test_retired_items_refused_after_retirement_and_accepted_earlier():
    vl = ValueList.objects.get(key="condition")
    item = ValueListItem.objects.get(value_list=vl, value="Poor")
    item.retired_at = datetime(2026, 6, 1, tzinfo=timezone.utc)
    item.save()
    c, cid = cls(), make_contract().client_id
    assert any("'Poor' is not in list Condition" in m for m in problems(c, {"condition": "Poor"}, client_id=cid))
    early = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert clean_values(c, {"condition": "Poor"}, client_id=cid, at=early) == {"condition": "Poor"}
    assert vl.current_items() == ["Good", "Fair"]


def test_value_list_item_not_deletable_and_key_validated():
    item = ValueListItem.objects.filter(value_list__key="condition").first()
    with pytest.raises(Exception):
        item.delete()
    group = ValueListGroup.objects.get(name="General")
    with pytest.raises(ValidationError):
        ValueList(group=group, key="Bad Key", name="x").full_clean()
    assert str(group) and str(ValueList.objects.get(key="condition")) and str(item)


# -- fields ----------------------------------------------------------------------------------


def test_shipped_fields_in_order():
    keys = list(Field.objects.order_by("order", "key").values_list("key", flat=True))
    assert keys == ["description", "manufacturer", "model", "serial", "barcode", "condition",
                    "date_installed", "client_asset_id", "notes"]
    assert Field.objects.get(key="barcode").unique
    assert field_for_role("barcode").key == "barcode" and field_for_role("") is None


def test_field_clean_rules():
    with pytest.raises(ValidationError):
        Field(key="l1", label="L", type="list", audience="customer").full_clean()
    with pytest.raises(ValidationError):
        Field(key="t1", label="T", type="text", audience="customer",
              value_list=ValueList.objects.get(key="condition")).full_clean()
    Field(key="l2", label="L", type="list", role="manufacturer", audience="customer", active=False).full_clean()
    assert str(Field.objects.get(key="model"))


def test_one_active_field_per_role():
    with pytest.raises(Exception):
        new_field("barcode2", role="barcode")


def test_applies_to_groups_classes_and_ancestors():
    root = ClassGroup.objects.get(name="CCTV")
    sub = ClassGroup.objects.create(name="Sub2", parent=root)
    deep = AssetClass.objects.create(group=sub, name="Deep2")
    other = cls("Rdr", "Access Control")
    f = new_field("zone")
    assert f.applies_to(deep) and f.applies_to(other)
    f.applies_to_groups.add(root)
    assert f.applies_to(deep) and not f.applies_to(other)
    g = new_field("lens")
    g.applies_to_classes.add(other)
    assert g.applies_to(other) and not g.applies_to(deep)
    assert {x.key for x in fields_for_class(other)} >= {"description", "lens"}
    assert "lens" not in {x.key for x in fields_for_class(deep)}


# -- clean_values ----------------------------------------------------------------------------


def test_clean_values_each_rule():
    new_field("n", "number")
    new_field("d", "date")
    new_field("y", "yesno")
    c, cid = cls(), make_contract().client_id
    ManufacturerAlias.objects.create(manufacturer=Manufacturer.objects.create(name="Acme"), alias="Acme Ltd")
    out = clean_values(c, {
        "description": "  hi  ", "n": "13.80", "d": "2026-03-04", "y": "Y", "manufacturer": "acme ltd",
        "condition": "Good", "notes": "   ",
    }, client_id=cid)
    assert out == {"description": "hi", "n": "13.8", "d": "2026-03-04", "y": True,
                   "manufacturer": "Acme", "condition": "Good"}
    assert clean_values(c, {"n": "1E+1"}, client_id=cid) == {"n": "10"}
    assert clean_values(c, {"y": "NO", "d": datetime(2026, 1, 2).date()}, client_id=cid) == {
        "y": False, "d": "2026-01-02"}
    msgs = problems(c, {"n": "abc", "d": "04/03/2026", "y": "maybe", "condition": "Awful",
                        "manufacturer": "Nobody", "zzz": "1"}, client_id=cid)
    for fragment in ("N: not a number", "D: not a date (YYYY-MM-DD)", "Y: not yes or no",
                     "Condition: 'Awful' is not in list Condition",
                     "Manufacturer: 'Nobody' is not in list Manufacturers", "unknown field zzz"):
        assert any(fragment in m for m in msgs), fragment
    assert problems(c, {"n": True}, client_id=cid) and problems(c, {"n": "NaN"}, client_id=cid)


def test_field_not_applying_to_class_refused():
    f = new_field("lens2")
    f.applies_to_classes.add(cls("Rdr", "Access Control"))
    assert any("lens2 does not apply" in m for m in problems(cls(), {"lens2": "x"}))


def test_barcode_unique_per_client_but_allowed_across_clients():
    c = cls()
    a = make_asset(values={"barcode": "BC-1"}, asset_class=c)
    cid = contract_for(a.site).client_id
    assert any(f"Barcode bc-1 is already used by {a.asset_ref}" in m
               for m in problems(c, {"barcode": "bc-1"}, client_id=cid))
    assert clean_values(c, {"barcode": "BC-1"}, client_id=cid, asset_id=a.pk) == {"barcode": "BC-1"}
    other = make_site(make_contract())
    make_asset(other, values={"barcode": "BC-1"}, asset_class=c)  # a different client: allowed
    Asset.objects.filter(pk=a.pk).update(status=Asset.Status.REMOVED)
    assert clean_values(c, {"barcode": "BC-1"}, client_id=cid) == {"barcode": "BC-1"}


# -- Asset -----------------------------------------------------------------------------------


def test_asset_value_str_and_clean_normalises():
    a = make_asset(values={"description": "Cam 1", "model": " M1 "})
    assert a.value("description") == "Cam 1" and a.value("serial") == ""
    assert str(a) == f"{a.asset_ref} Cam 1"
    a.full_clean()
    assert a.values["model"] == "M1"


def test_retired_field_keys_kept_unchecked():
    f = new_field("old")
    a = make_asset(values={"description": "d", "old": "keep"})
    f.active = False
    f.save()
    a.full_clean()
    assert a.values["old"] == "keep"


def test_container_needs_barcode_and_parent_rules():
    box = cls("Cabinet", "CCTV", container=True)
    site = make_site()
    with pytest.raises(ValidationError, match="container needs a barcode"):
        make_asset(site, asset_class=box).full_clean()
    parent = make_asset(site, asset_class=box, values={"description": "P", "barcode": "P-1"})
    child = make_asset(site, values={"description": "c"})
    child.parent = parent
    child.full_clean()

    child.parent = make_asset(site, values={"description": "plain"})
    with pytest.raises(ValidationError, match="parent is not a container"):
        child.full_clean()

    other_site_box = make_asset(asset_class=box, values={"barcode": "P-2"})
    child.parent = other_site_box
    with pytest.raises(ValidationError, match="parent is on another site"):
        child.full_clean()

    retired = make_asset(site, asset_class=box, values={"barcode": "P-3"}, status=Asset.Status.REMOVED)
    child.parent = retired
    with pytest.raises(ValidationError, match="parent is not active"):
        child.full_clean()


def test_parent_loops_refused():
    box = cls("Rack", "CCTV", container=True)
    site = make_site()
    a = make_asset(site, asset_class=box, values={"barcode": "R-1"})
    b = make_asset(site, asset_class=box, values={"barcode": "R-2"})
    b.parent = a
    b.save()
    a.parent = b
    with pytest.raises(ValidationError, match="would make a loop"):
        a.full_clean()
    a.parent = a
    with pytest.raises(ValidationError, match="would make a loop"):
        a.full_clean()
