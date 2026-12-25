from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from sara.core.models import Subsystem
from sara.core.tests.helpers import freq, make_site
from sara.modules.work_order_rules import api

pytestmark = pytest.mark.django_db


def args():
    site = make_site()
    return dict(contract_id=site.contract_id, site_id=site.pk,
                subsystem_id=Subsystem.objects.get(name="Fire").pk,
                frequency_id=freq("6M").pk, valid_from=date(2026, 1, 1))


def test_upsert_is_idempotent_and_updates():
    a = args()
    first = api.upsert_rule(**a, client_wo="C1")
    assert api.upsert_rule(**a, client_wo="C2") == first
    rows = api.list_rules(a["contract_id"])
    assert len(rows) == 1 and rows[0]["client_wo"] == "C2" and rows[0]["scope_buildings"] == []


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
    one = api.upsert_rule(**a, scope_buildings=["B", "A"])
    assert api.upsert_rule(**a, scope_buildings=["A", "B"]) == one
