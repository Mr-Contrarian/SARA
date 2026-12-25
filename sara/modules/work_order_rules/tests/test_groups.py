from datetime import date

import pytest
from django.core.exceptions import ValidationError

from sara.core.models import AssetClass, ClassGroup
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
    base = dict(contract=t["site"].contract, site=t["site"], class_group=group, frequency=t["f"],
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


def test_scope_level2_needs_one_level1_and_bad_scope_shape(tree):
    with pytest.raises(ValidationError) as err:
        make_rule(tree, tree["root"], scope_level2="G").full_clean()
    assert "scope_level2" in err.value.message_dict
    with pytest.raises(ValidationError) as err:
        make_rule(tree, tree["root"], scope_level1="oops").full_clean()
    assert "scope_level1" in err.value.message_dict
    assert "A G" in make_rule(tree, tree["root"], scope_level1=["A"], scope_level2="G").describe()


def test_rules_matching_group_ancestor_scope_and_dates(tree):
    t = tree
    leaf_class = AssetClass.objects.create(group=t["child"], name="Panel X")
    whole = api.upsert_rule(contract_id=t["site"].contract_id, site_id=t["site"].pk,
                            class_group_id=t["root"].pk, frequency_id=t["f"].pk,
                            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31), client_wo="W")
    scoped = api.upsert_rule(contract_id=t["site"].contract_id, site_id=t["site"].pk,
                             class_group_id=t["root"].pk, frequency_id=t["f"].pk,
                             valid_from=date(2027, 1, 1), valid_to=date(2027, 12, 31),
                             scope_level1=["A"], scope_level2="G")
    args = (t["site"].pk, leaf_class.pk, t["f"].pk)
    assert api.rules_matching(*args, "A", "G", date(2026, 6, 1)) == [whole]
    assert api.rules_matching(*args, "Z", "", date(2026, 6, 1)) == [whole]
    assert api.rules_matching(*args, "A", "G", date(2027, 6, 1)) == [scoped]
    assert api.rules_matching(*args, "B", "G", date(2027, 6, 1)) == []
    assert api.rules_matching(*args, "A", "1", date(2027, 6, 1)) == []
    assert api.rules_matching(*args, "A", "G", date(2025, 1, 1)) == []
    sibling_class = AssetClass.objects.create(group=t["sibling"], name="Pump X")
    child_rule = api.upsert_rule(contract_id=t["site"].contract_id, site_id=t["site"].pk,
                                 class_group_id=t["child"].pk, frequency_id=t["f"].pk,
                                 valid_from=date(2028, 1, 1))
    assert child_rule in api.rules_matching(*args, "A", "G", date(2028, 6, 1))
    assert child_rule not in api.rules_matching(t["site"].pk, sibling_class.pk, t["f"].pk, "A", "G", date(2028, 6, 1))
    assert all("class_group_id" in r for r in api.list_rules(t["site"].contract_id))
