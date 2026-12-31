"""Stage 4a5-1 test round: a new round copies its numbers from the latest earlier round of the same site and contract."""
from datetime import date

import pytest

from sara.core.models import ClassGroup, Round
from sara.core.tests.helpers import contract_for, freq, make_site
from sara.modules.work_order_rules import api

pytestmark = pytest.mark.django_db


def new_round(site, contract, label, start):
    rnd = Round.objects.create(site=site, contract=contract, period_label=label, planned_start=start)
    rnd.frequencies.set([freq("6M")])
    return rnd


def test_round_three_is_planned_with_round_twos_numbers_not_round_ones():
    site = make_site()
    contract = contract_for(site)
    rule_id = api.upsert_rule(
        contract_id=contract.pk, site_id=site.pk, class_group_id=ClassGroup.objects.get(name="Fire").pk,
        frequency_id=freq("6M").pk, valid_from=date(2026, 1, 1), client_wo="RULE-C", contractor_wo="RULE-K")
    one = new_round(site, contract, "R1", date(2027, 1, 1))
    assert api.create_round_numbers(one.pk) == 1
    assert api.round_numbers(one.pk)[rule_id] == {"client_wo": "RULE-C", "contractor_wo": "RULE-K"}  # from the rule
    api.set_round_numbers(one.pk, {rule_id: {"client_wo": "ONE-C", "contractor_wo": "ONE-K"}})
    two = new_round(site, contract, "R2", date(2027, 7, 1))
    api.create_round_numbers(two.pk)
    assert api.round_numbers(two.pk)[rule_id] == {"client_wo": "ONE-C", "contractor_wo": "ONE-K"}
    api.set_round_numbers(two.pk, {rule_id: {"client_wo": "TWO-C", "contractor_wo": "TWO-K"}})  # round 2 edited
    three = new_round(site, contract, "R3", date(2028, 1, 1))
    api.create_round_numbers(three.pk)
    assert api.round_numbers(three.pk)[rule_id] == {"client_wo": "TWO-C", "contractor_wo": "TWO-K"}
    assert api.round_numbers(one.pk)[rule_id]["client_wo"] == "ONE-C"  # the earlier rounds are untouched
