from sara.core.tests.helpers import contract_for  # noqa: E402
import pytest

from sara.core import containers
from sara.core.models import AssetClass, ClassGroup, Location

from .helpers import make_asset, make_site

pytestmark = pytest.mark.django_db


def klass(name, container=False):
    return AssetClass.objects.get_or_create(
        group=ClassGroup.objects.get(name="CCTV"), name=name, defaults={"container": container}
    )[0]


def loc(site, *levels):
    padded = list(levels) + [""] * (4 - len(levels))
    names = dict(zip(("level1", "level2", "level3", "level4"), padded))
    return Location.objects.get_or_create(site=site, **names)[0]


def box(site, where, barcode, name="Cabinet"):
    return make_asset(site, location=where, asset_class=klass(name, True), values={"barcode": barcode})


def test_perimeter_cabinet_suggested_from_level_three():
    site = make_site()
    cabinet = box(site, loc(site, "Block A", "Perimeter", "Zone 3"), "EC-3")
    box(site, loc(site, "Block A", "Perimeter", "Zone 4"), "EC-4")
    inside = make_asset(site, location=loc(site, "Block A", "Perimeter", "Zone 3", "EC Cabinet 3"))
    assert containers.suggest_parents(inside) == [cabinet]


def test_comms_rack_found_at_full_path_sorted_by_barcode():
    site = make_site()
    where = loc(site, "Block A", "L1", "Comms", "Rack Row")
    r2 = box(site, where, "RK-2", "Rack")
    r1 = box(site, where, "RK-1", "Rack")
    box(site, loc(site, "Block A", "L1"), "HI-1")  # shorter path: not reached
    gear = make_asset(site, location=where)
    assert containers.suggest_parents(gear) == [r1, r2]


def test_no_suggestion_and_self_and_descendants_excluded():
    site = make_site()
    lone = make_asset(site, location=loc(site, "Nowhere"))
    assert containers.suggest_parents(lone) == []
    outer = box(site, loc(site, "X"), "OUT")
    inner = box(site, loc(site, "X"), "IN")
    inner.parent = outer
    inner.save()
    assert containers.suggest_parents(outer) == []  # inner is a descendant, outer is itself
    assert containers.suggest_parents(inner) == [outer]


def test_accept_suggestions_fills_only_single_suggestions():
    site = make_site()
    single = box(site, loc(site, "S1"), "ONLY")
    a = make_asset(site, location=loc(site, "S1"))
    box(site, loc(site, "S2"), "T-1")
    box(site, loc(site, "S2"), "T-2")
    two = make_asset(site, location=loc(site, "S2"))
    none = make_asset(site, location=loc(site, "S3"))
    assert containers.accept_suggestions([a.pk, two.pk, none.pk]) == 1
    a.refresh_from_db()
    two.refresh_from_db()
    assert a.parent == single and two.parent is None
    assert containers.accept_suggestions([a.pk]) == 0  # already has a parent


def test_contents_any_depth_and_find_by_barcode():
    site = make_site()
    where = loc(site, "B")
    rack = box(site, where, "RACK-9", "Rack")
    chassis = box(site, where, "CH-9", "Chassis")
    chassis.parent = rack
    chassis.save()
    card = make_asset(site, location=where, values={"barcode": "CARD-9"})
    card.parent = chassis
    card.save()
    assert containers.contents(rack) == sorted([chassis, card], key=lambda a: a.asset_ref)
    client_id = contract_for(site).client_id
    found = containers.find_by_barcode(client_id, " rack-9 ")
    assert found[0] == rack and set(found[1:]) == {chassis, card}
    assert containers.find_by_barcode(client_id, "card-9") == [card]
    assert containers.find_by_barcode(client_id, "nope") == []
    assert containers.find_by_barcode(client_id, "") == []
    assert containers.find_by_barcode(client_id + 999, "RACK-9") == []
