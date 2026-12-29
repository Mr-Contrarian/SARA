from sara.core.tests.helpers import contract_for  # noqa: E402
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import transaction

from sara.core.locations import scope_node
from sara.core.models import AssetClass, ClassGroup, Location
from sara.core.tests.helpers import freq, make_site
from sara.modules.work_order_rules import api
from sara.modules.work_order_rules.models import WorkOrderRule
from sara.modules.work_order_rules.overlap import groups_related

pytestmark = pytest.mark.django_db


@pytest.fixture
def tree():
    site = make_site()
    root = ClassGroup.objects.get(name="Fire")
    child = ClassGroup.objects.create(name="Fire Panels", parent=root)
    sibling = ClassGroup.objects.create(name="Fire Pumps", parent=root)
    return {"site": site, "root": root, "child": child, "sibling": sibling, "f": freq("6M")}


def make_rule(t, group, **kw):
    base = dict(contract=contract_for(t["site"]), site=t["site"], class_group=group, frequency=t["f"],
                valid_from=date(2026, 1, 1))
    base.update(kw)
    return WorkOrderRule(**base)


def test_groups_related_pure():
    assert groups_related(1, [], 1, [])
    assert groups_related(2, [1], 1, [])
    assert groups_related(1, [], 2, [1])
    assert not groups_related(2, [1], 3, [1])


def test_overlap_across_ancestor_and_descendant_groups(tree):
    make_rule(tree, tree["root"], client_wo="ROOT").save()
    with pytest.raises(ValidationError, match="Overlaps"):
        make_rule(tree, tree["child"]).full_clean()
    other = make_rule(tree, tree["root"], valid_from=date(2024, 1, 1), valid_to=date(2024, 12, 31))
    other.full_clean()  # disjoint dates: fine


def test_descendant_rule_blocks_ancestor_rule(tree):
    make_rule(tree, tree["child"]).save()
    with pytest.raises(ValidationError, match="Overlaps"):
        make_rule(tree, tree["root"]).full_clean()


def test_no_overlap_across_sibling_groups(tree):
    make_rule(tree, tree["child"]).save()
    make_rule(tree, tree["sibling"]).full_clean()


def test_scope_links_must_be_scope_nodes_on_the_rules_site(tree):
    t = tree
    deep = Location.objects.create(site=t["site"], level1="A", level2="G", level3="R1")
    other_site_node = scope_node(make_site().pk, "A")
    rule = make_rule(t, t["root"])
    rule.save()
    for bad in (deep, other_site_node):
        with pytest.raises(ValidationError), transaction.atomic():
            rule.scope_locations.add(bad)
    rule._pending_scope = [deep]
    assert "scope_locations" in pytest.raises(ValidationError, rule.full_clean).value.message_dict
    rule._pending_scope = [scope_node(t["site"].pk, "A", "G")]
    assert "A / G" in rule.describe()


def test_rules_matching_and_covered_pairs(tree):
    t = tree
    site_id, cid = t["site"].pk, contract_for(t["site"]).pk
    leaf_class = AssetClass.objects.create(group=t["child"], name="Panel X")
    ag = scope_node(site_id, "A", "G")
    a1 = scope_node(site_id, "A", "1")
    loc_ag = Location.objects.create(site=t["site"], level1="A", level2="G", level3="R1")
    loc_a1 = Location.objects.create(site=t["site"], level1="A", level2="1", level3="R1")
    loc_b = Location.objects.create(site=t["site"], level1="B", level2="G")
    base = dict(contract_id=cid, site_id=site_id, frequency_id=t["f"].pk)
    whole = api.upsert_rule(**base, class_group_id=t["root"].pk, valid_from=date(2026, 1, 1),
                            valid_to=date(2026, 12, 31), client_wo="W")
    scoped = api.upsert_rule(**base, class_group_id=t["root"].pk, valid_from=date(2027, 1, 1),
                             valid_to=date(2027, 12, 31), scope_location_ids=[ag.pk])
    args = (site_id, leaf_class.pk, t["f"].pk)
    assert api.rules_matching(*args, loc_ag.pk, date(2026, 6, 1)) == [whole]
    assert api.rules_matching(*args, loc_b.pk, date(2026, 6, 1)) == [whole]
    assert api.rules_matching(*args, loc_ag.pk, date(2027, 6, 1)) == [scoped]
    assert api.rules_matching(*args, loc_b.pk, date(2027, 6, 1)) == []
    assert api.rules_matching(*args, loc_a1.pk, date(2027, 6, 1)) == []
    assert api.rules_matching(*args, loc_ag.pk, date(2025, 1, 1)) == []
    sibling_class = AssetClass.objects.create(group=t["sibling"], name="Pump X")
    child_rule = api.upsert_rule(**base, class_group_id=t["child"].pk, valid_from=date(2028, 1, 1),
                                 scope_location_ids=[a1.pk])
    assert api.rules_matching(*args, loc_a1.pk, date(2028, 6, 1)) == [child_rule]
    assert api.rules_matching(site_id, sibling_class.pk, t["f"].pk, loc_a1.pk, date(2028, 6, 1)) == []
    listed = api.list_rules(cid)
    assert all("class_group_id" in r for r in listed)
    assert {r["id"]: r["scope_location_ids"] for r in listed}[scoped] == [ag.pk]
    # covered_pairs: pairs with at least one item and one matching rule
    other_freq = freq("12M")
    pairs = api.covered_pairs(site_id, [(leaf_class.pk, loc_ag.pk), (leaf_class.pk, loc_b.pk)],
                              [t["f"].pk, other_freq.pk], date(2027, 6, 1), contract_id=cid)
    assert pairs == {(leaf_class.pk, t["f"].pk)}
    assert api.covered_pairs(site_id, [(leaf_class.pk, loc_b.pk)], [t["f"].pk], date(2027, 6, 1), contract_id=cid) == set()
