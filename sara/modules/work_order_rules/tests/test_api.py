from datetime import date
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.core.exceptions import ValidationError

from sara.core.models import ClassGroup
from sara.core.tests.helpers import freq, make_site, contract_for
from sara.modules.work_order_rules import api

pytestmark = pytest.mark.django_db


def args():
    site = make_site()
    return dict(contract_id=contract_for(site).pk, site_id=site.pk,
                class_group_id=ClassGroup.objects.get(name="Fire").pk,
                frequency_id=freq("6M").pk, valid_from=date(2026, 1, 1))


def test_upsert_is_idempotent_and_updates():
    a = args()
    first = api.upsert_rule(**a, client_wo="C1")
    assert api.upsert_rule(**a, client_wo="C2") == first
    rows = api.list_rules(a["contract_id"])
    assert len(rows) == 1 and rows[0]["client_wo"] == "C2" and rows[0]["scope_location_ids"] == []


def test_upsert_overlap_raises():
    a = args()
    api.upsert_rule(**a)
    with pytest.raises(ValidationError):
        api.upsert_rule(**{**a, "valid_from": date(2026, 6, 1)})


def test_fixed_rule_roundtrip():
    a = args()
    api.upsert_rule(**a, billing_mode="fixed_per_round", fixed_amount=Decimal("10.50"))
    row = api.list_rules(a["contract_id"])[0]
    assert row["billing_mode"] == "fixed_per_round" and row["fixed_amount"] == Decimal("10.50")


def test_scope_order_does_not_matter():
    a = args()
    from sara.core.locations import scope_node

    ids = [scope_node(a["site_id"], "B").pk, scope_node(a["site_id"], "A").pk]
    one = api.upsert_rule(**a, scope_location_ids=ids)
    assert api.upsert_rule(**a, scope_location_ids=list(reversed(ids))) == one


def test_move_impact_names_rules_that_stop_or_start_covering(client=None):
    from sara.core.models import Asset, AssetClass, Location
    from sara.core.tests.helpers import make_asset

    site = make_site()
    group = ClassGroup.objects.get(name="CCTV")
    a_loc = Location.objects.create(site=site, level1="Block A")
    b_loc = Location.objects.create(site=site, level1="Block B")
    c_loc = Location.objects.create(site=site, level1="Block C")
    base = dict(contract_id=contract_for(site).pk, site_id=site.pk, class_group_id=group.pk,
                frequency_id=freq("6M").pk, valid_from=date(2020, 1, 1))
    rule_a = api.upsert_rule(**base, scope_location_ids=[a_loc.pk])
    rule_b = api.upsert_rule(**{**base, "frequency_id": freq("12M").pk}, scope_location_ids=[b_loc.pk])
    api.upsert_rule(**{**base, "frequency_id": freq("3M").pk})  # whole site: never changes
    asset = make_asset(site=site, location=a_loc)
    stop, start = api.move_impact([asset.pk], b_loc.pk)
    assert stop["count"] == 1 and f"rule #{rule_a}" in stop["details"][0]
    assert start["count"] == 1 and f"rule #{rule_b}" in start["details"][0]
    stop, start = api.move_impact([asset.pk], c_loc.pk)
    assert (stop["count"], start["count"]) == (1, 0)
    other = make_asset(site=site, location=a_loc, asset_class=AssetClass.objects.get_or_create(
        group=ClassGroup.objects.get(name="Fire"), name="Other class")[0])
    assert [i["count"] for i in api.move_impact([other.pk], b_loc.pk)] == [0, 0]


def test_class_group_lookups_do_not_grow_with_the_number_of_classes():
    """4a10 fix 2: the class tree is read once per call, not walked per class (Asset Register, Defect Report)."""
    from sara.core.models import AssetClass, Location

    site = make_site()
    loc = Location.objects.get_or_create(site=site, level1="B1")[0]
    cctv = ClassGroup.objects.get(name="CCTV")
    child = ClassGroup.objects.create(parent=cctv, name="4a10 child")
    classes = [AssetClass.objects.create(group=child, name=f"4a10 class {i}") for i in range(12)]
    rule = dict(contract_id=contract_for(site).pk, site_id=site.pk, class_group_id=cctv.pk,
                frequency_id=freq("6M").pk, valid_from=date(2026, 1, 1))
    api.upsert_rule(**rule, client_wo="W1")

    def run(n):
        items = [(i, c.pk, loc.pk) for i, c in enumerate(classes[:n])]
        with CaptureQueriesContext(connection) as ctx:
            found = api.asset_work_orders(site.pk, items, [freq("6M").pk], date(2026, 6, 1))
        assert all(found[i][0]["client_wo"] == "W1" for i in range(n))  # the ancestor group's rule still matches
        return len(ctx)

    assert run(12) == run(1)
