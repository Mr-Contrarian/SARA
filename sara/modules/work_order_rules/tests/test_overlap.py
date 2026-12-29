from sara.core.tests.helpers import contract_for  # noqa: E402
from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError
from hypothesis import given, strategies as st

from sara.core.locations import scope_node
from sara.core.models import ClassGroup, Location
from sara.core.tests.helpers import freq, make_site
from sara.modules.work_order_rules.models import WorkOrderRule
from sara.modules.work_order_rules.overlap import ranges_intersect, scopes_intersect

days = st.integers(min_value=0, max_value=400).map(lambda n: date(2026, 1, 1) + timedelta(days=n))
open_or_day = st.one_of(st.none(), days)
node_pairs = st.tuples(st.sampled_from(["A", "B", "C"]), st.sampled_from(["", "G", "1"]))
scopes = st.lists(node_pairs, unique=True, max_size=3).map(
    lambda pairs: [Location(site_id=1, level1=a, level2=b) for a, b in pairs]
)


def _valid_range(start, end):
    return end is None or end >= start


@given(days, open_or_day, days, open_or_day)
def test_ranges_symmetric(a_from, a_to, b_from, b_to):
    if _valid_range(a_from, a_to) and _valid_range(b_from, b_to):
        assert ranges_intersect(a_from, a_to, b_from, b_to) == ranges_intersect(b_from, b_to, a_from, a_to)


@given(days, open_or_day, days, open_or_day)
def test_ranges_match_day_by_day(a_from, a_to, b_from, b_to):
    if not (_valid_range(a_from, a_to) and _valid_range(b_from, b_to)):
        return
    horizon = date(2028, 1, 1)
    end_a, end_b = a_to or horizon, b_to or horizon
    shared = any(
        a_from <= d <= end_a and b_from <= d <= end_b
        for d in (date(2026, 1, 1) + timedelta(days=n) for n in range(0, 800))
    )
    assert ranges_intersect(a_from, a_to, b_from, b_to) == shared


@given(scopes, scopes)
def test_scopes_symmetric(a, b):
    assert scopes_intersect(a, b) == scopes_intersect(b, a)


@given(scopes)
def test_whole_site_intersects_everything(a):
    assert scopes_intersect([], a) and scopes_intersect(a, [])


def n(level1, level2=""):
    return Location(site_id=1, level1=level1, level2=level2)


@given(st.sampled_from(["A", "B"]), st.sampled_from(["G", "1"]), st.sampled_from(["G", "1"]))
def test_same_building_different_level2_nodes_do_not_intersect(b, la, lb):
    assert scopes_intersect([n(b, la)], [n(b, lb)]) == (la == lb)


def test_disjoint_buildings_do_not_intersect():
    assert not scopes_intersect([n("A")], [n("B")])
    assert scopes_intersect([n("A"), n("B")], [n("B"), n("C")])


def test_same_building_level1_node_covers_a_level2_node():
    assert scopes_intersect([n("A")], [n("A", "G")])


# ---- model-level behaviour -------------------------------------------------




@pytest.fixture
def setup():
    site = make_site()
    return {"contract": contract_for(site), "site": site, "sub": ClassGroup.objects.get(name="Fire"), "f": freq("6M")}


def rule(setup, scope=(), **kw):
    """An unsaved rule; `scope` is a list of (level1, level2) nodes, linked when the rule is saved."""
    nodes = [scope_node(setup["site"].pk, a, b) for a, b in scope]
    base = dict(contract=setup["contract"], site=setup["site"], class_group=setup["sub"], frequency=setup["f"],
                valid_from=date(2026, 1, 1))
    base.update(kw)
    r = WorkOrderRule(**base)
    r._pending_scope = nodes
    r.save = lambda *a, _save=r.save, **k: (_save(*a, **k), r.scope_locations.set(nodes), None)[-1]
    return r


@pytest.mark.django_db
def test_overlap_refused_naming_the_clash(setup):
    first = rule(setup, client_wo="C-100")
    first.full_clean()
    first.save()
    with pytest.raises(ValidationError) as err:
        rule(setup, valid_from=date(2026, 6, 1)).full_clean()
    message = " ".join(err.value.messages)
    assert f"rule #{first.pk}" in message and "C-100" in message and "Overlaps" in message


@pytest.mark.django_db
def test_no_overlap_when_dates_disjoint(setup):
    rule(setup, valid_to=date(2026, 12, 31)).save()
    rule(setup, valid_from=date(2027, 1, 1)).full_clean()


@pytest.mark.django_db
def test_open_ended_blocks_later_rule(setup):
    rule(setup).save()
    with pytest.raises(ValidationError):
        rule(setup, valid_from=date(2030, 1, 1)).full_clean()


@pytest.mark.django_db
def test_other_frequency_or_subsystem_not_a_clash(setup):
    rule(setup).save()
    rule(setup, frequency=freq("12M")).full_clean()
    rule(setup, class_group=ClassGroup.objects.get(name="CCTV")).full_clean()


@pytest.mark.django_db
def test_building_scopes(setup):
    rule(setup, scope=[("A", "")]).save()
    rule(setup, scope=[("B", "")]).full_clean()
    with pytest.raises(ValidationError):
        rule(setup, scope=[("A", ""), ("B", "")]).full_clean()
    with pytest.raises(ValidationError):
        rule(setup).full_clean()


@pytest.mark.django_db
def test_levels_in_same_building_do_not_clash(setup):
    rule(setup, scope=[("A", "G")]).save()
    rule(setup, scope=[("A", "1")]).full_clean()
    with pytest.raises(ValidationError):
        rule(setup, scope=[("A", "G")]).full_clean()


@pytest.mark.django_db
def test_editing_a_rule_does_not_clash_with_itself(setup):
    r = rule(setup)
    r.save()
    r.client_wo = "edited"
    r.full_clean()


@pytest.mark.django_db
def test_level2_scope_must_be_a_single_node(setup):
    with pytest.raises(ValidationError) as err:
        rule(setup, scope=[("A", "G"), ("B", "")]).full_clean()
    assert "scope_locations" in err.value.message_dict
    with pytest.raises(ValidationError):
        rule(setup, scope=[("A", "G"), ("A", "1")]).full_clean()
    rule(setup, scope=[("A", "G")]).full_clean()


@pytest.mark.django_db
def test_fixed_mode_needs_amount(setup):
    with pytest.raises(ValidationError) as err:
        rule(setup, billing_mode="fixed_per_round").full_clean()
    assert "fixed_amount" in err.value.message_dict
    rule(setup, billing_mode="fixed_per_round", fixed_amount=100).full_clean()
    rule(setup, billing_mode="per_asset").full_clean()


@pytest.mark.django_db
def test_valid_to_before_from_refused(setup):
    with pytest.raises(ValidationError):
        rule(setup, valid_to=date(2025, 1, 1)).full_clean()


@pytest.mark.django_db
def test_site_must_belong_to_contract(setup):
    other = make_site()
    with pytest.raises(ValidationError):
        rule(setup, site=other).full_clean()


@pytest.mark.django_db
def test_admin_refuses_overlap_with_message(client, setup):
    from django.contrib.auth import get_user_model

    first = rule(setup, client_wo="C-777")
    first.save()
    user = get_user_model().objects.create_superuser("boss", "b@example.test", "pw-for-tests-1")
    client.force_login(user)
    data = {
        "contract": setup["contract"].pk, "site": setup["site"].pk, "class_group": setup["sub"].pk,
        "frequency": setup["f"].pk, "client_wo": "x",
        "contractor_wo": "", "valid_from": "2026-03-01", "valid_to": "", "billable": "on",
        "billing_mode": "per_asset", "fixed_amount": "",
    }
    response = client.post("/admin/work_order_rules/workorderrule/add/", data)
    assert response.status_code == 200
    assert b"Overlaps" in response.content and f"rule #{first.pk}".encode() in response.content
    assert WorkOrderRule.objects.count() == 1
