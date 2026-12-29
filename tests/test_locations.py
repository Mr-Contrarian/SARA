from sara.core.tests.helpers import contract_for  # noqa: E402
"""Stage 3b-1 2.3: core location helpers and rule scope links (spec 5, rule 3)."""
from datetime import date

import pytest
from django.core.exceptions import ValidationError

from sara.core.locations import covers, is_scope_node, rename_level, scope_node
from sara.core.models import AuditEntry, Location
from sara.core.tests.helpers import freq, make_asset, make_site
from sara.modules.work_order_rules import api

pytestmark = pytest.mark.django_db


def test_scope_node_get_or_create_and_coverage():
    site = make_site()
    a = scope_node(site.pk, "A")
    assert scope_node(site.pk, "A").pk == a.pk
    ag = scope_node(site.pk, "A", "G")
    deep = Location.objects.create(site=site, level1="A", level2="G", level3="R", level4="X")
    other_level2 = Location.objects.create(site=site, level1="A", level2="1", level3="R")
    assert covers(a, deep) and covers(a, ag) and covers(ag, deep) and covers(a, a)
    assert not covers(ag, other_level2) and not covers(ag, a)
    assert not covers(scope_node(make_site().pk, "A"), deep)  # other site
    assert is_scope_node(a) and is_scope_node(ag) and not is_scope_node(deep)
    with pytest.raises(ValidationError):
        scope_node(site.pk, "")


def test_rename_level_keeps_every_rule_matching_the_same_assets():
    site = make_site()
    asset = make_asset(site, location=Location.objects.create(site=site, level1="Block A", level2="G", level3="R1"))
    node = scope_node(site.pk, "Block A")
    base = dict(contract_id=contract_for(site).pk, site_id=site.pk, class_group_id=asset.asset_class.group_id, frequency_id=freq("6M").pk)
    rule = api.upsert_rule(**base, valid_from=date(2026, 1, 1), scope_location_ids=[node.pk])
    on = date(2026, 6, 1)
    before = api.rules_matching(site.pk, asset.asset_class_id, base["frequency_id"], asset.location_id, on)
    assert before == [rule]
    changed = rename_level(site.pk, 1, "Block A", "Admin Block")
    assert changed == 2  # the scope node and the asset's location
    asset.refresh_from_db()
    assert asset.location.level1 == "Admin Block"
    assert api.rules_matching(site.pk, asset.asset_class_id, base["frequency_id"], asset.location_id, on) == [rule]
    assert AuditEntry.objects.filter(model="core.Location", action="update").count() >= 2  # saved one at a time


def test_rename_level_below_level_one_needs_the_path_above_and_refuses_collisions():
    site = make_site()
    Location.objects.create(site=site, level1="A", level2="G", level3="R1")
    Location.objects.create(site=site, level1="B", level2="G", level3="R1")
    assert rename_level(site.pk, 2, ("A", "G"), "Ground") == 1
    assert sorted(Location.objects.filter(site=site).values_list("level1", "level2")) == [("A", "Ground"), ("B", "G")]
    Location.objects.create(site=site, level1="A", level2="First", level3="R1")
    with pytest.raises(ValidationError, match="already exists"):
        rename_level(site.pk, 2, ("A", "First"), "Ground")
    assert Location.objects.filter(site=site, level1="A", level2="First").exists()  # nothing half-done
    with pytest.raises(ValidationError):
        rename_level(site.pk, 2, ("A",), "X")
    assert rename_level(site.pk, 1, "A", "A") == 0
