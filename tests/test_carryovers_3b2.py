from sara.core.tests.helpers import contract_for  # noqa: E402
"""Stage 3b-2 section 2.2 and 2.3: integrity rules held by the database, tested with raw SQL."""
from datetime import date

import pytest
from django.db import IntegrityError, connection, transaction

from sara.core.models import (
    AssetClass, AssetClassAlias, ClassGroup, Location, Manufacturer, ManufacturerAlias,
)
from sara.core.tests.helpers import freq, make_site
from sara.modules.work_order_rules.models import WorkOrderRule

pytestmark = pytest.mark.django_db

RULE_MSG = "A rule's scope location must be a level 1 or level 2 location on the rule's site."


def _sql(sql, params):
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute(sql, params)


def test_renaming_a_class_to_an_alias_is_refused_by_the_database():
    group = ClassGroup.objects.first()
    a = AssetClass.objects.create(group=group, name="Rename A")
    b = AssetClass.objects.create(group=group, name="Rename B")
    AssetClassAlias.objects.create(asset_class=a, alias="Short Name")
    with pytest.raises(IntegrityError) as exc:
        _sql("UPDATE core_assetclass SET name = %s WHERE id = %s", ["  short NAME ", b.pk])
    assert "'short NAME' is already a name or alias of Rename A." in str(exc.value)
    _sql("UPDATE core_assetclass SET name = %s WHERE id = %s", ["Rename B2", b.pk])  # unrelated names are fine
    _sql("UPDATE core_assetclass SET name = %s WHERE id = %s", ["Rename A2", a.pk])  # the owner too, no clash


def test_renaming_a_manufacturer_to_an_alias_is_refused_by_the_database():
    a = Manufacturer.objects.create(name="Maker One")
    b = Manufacturer.objects.create(name="Maker Two")
    ManufacturerAlias.objects.create(manufacturer=a, alias="M1 Ltd")
    with pytest.raises(IntegrityError) as exc:
        _sql("UPDATE core_manufacturer SET name = %s WHERE id = %s", ["m1 ltd", b.pk])
    assert "'m1 ltd' is already a name or alias of Maker One." in str(exc.value)
    _sql("UPDATE core_manufacturer SET name = %s WHERE id = %s", ["Maker Three", b.pk])


def test_creating_a_class_named_like_an_alias_is_refused_through_the_orm_too():
    a = AssetClass.objects.create(group=ClassGroup.objects.first(), name="Create A")
    AssetClassAlias.objects.create(asset_class=a, alias="Create Alias")
    with pytest.raises(IntegrityError, match="is already a name or alias of Create A"):
        with transaction.atomic():
            AssetClass.objects.create(group=a.group, name="create alias")


def _rule():
    site = make_site()
    group = ClassGroup.objects.get(name="CCTV")
    rule = WorkOrderRule.objects.create(
        contract=contract_for(site), site=site, class_group=group, frequency=freq("6M"), valid_from=date(2026, 1, 1))
    return site, rule


def _link(rule_pk, location_pk):
    _sql("INSERT INTO work_order_rules_workorderrule_scope_locations (workorderrule_id, location_id) VALUES (%s, %s)",
         [rule_pk, location_pk])


def test_scope_link_to_another_sites_location_is_refused_by_the_database():
    site, rule = _rule()
    other = Location.objects.create(site=make_site(), level1="X")
    with pytest.raises(IntegrityError) as exc:
        _link(rule.pk, other.pk)
    assert RULE_MSG in str(exc.value)


@pytest.mark.parametrize("levels", [("B", "L", "A", ""), ("B", "L", "A", "R")], ids=["level3", "level4"])
def test_scope_link_to_a_deep_location_is_refused_by_the_database(levels):
    site, rule = _rule()
    deep = Location.objects.create(site=site, **{f"level{i}": v for i, v in enumerate(levels, start=1)})
    with pytest.raises(IntegrityError) as exc:
        _link(rule.pk, deep.pk)
    assert RULE_MSG in str(exc.value)


def test_scope_link_to_a_scope_node_on_the_rules_site_is_accepted():
    site, rule = _rule()
    l1 = Location.objects.create(site=site, level1="Block")
    l2 = Location.objects.create(site=site, level1="Block", level2="Ground")
    _link(rule.pk, l1.pk)
    _link(rule.pk, l2.pk)
    assert rule.scope_locations.count() == 2
