"""Public interface of Work Order Rules."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from .models import WorkOrderRule
from .overlap import ranges_intersect, scopes_intersect  # noqa: F401  (re-exported)


def upsert_rule(
    *, contract_id: int, site_id: int, subsystem_id: int, frequency_id: int, valid_from: date,
    scope_buildings: list[str] | None = None, scope_level: str = "", client_wo: str = "",
    contractor_wo: str = "", valid_to: date | None = None, billable: bool = True,
    billing_mode: str = "per_asset", fixed_amount: Decimal | None = None,
) -> int:
    """Create the rule, or update the one with the same site, subsystem, frequency, scope and
    valid_from. The rule is validated (overlap included); ValidationError on a clash. Returns its id."""
    buildings = sorted(scope_buildings or [])
    existing = [
        r for r in WorkOrderRule.objects.filter(
            site_id=site_id, subsystem_id=subsystem_id, frequency_id=frequency_id, valid_from=valid_from
        )
        if sorted(r.scope_buildings) == buildings and r.scope_level == scope_level
    ]
    rule = existing[0] if existing else WorkOrderRule(
        contract_id=contract_id, site_id=site_id, subsystem_id=subsystem_id,
        frequency_id=frequency_id, valid_from=valid_from,
    )
    rule.scope_buildings, rule.scope_level = buildings, scope_level
    rule.client_wo, rule.contractor_wo, rule.valid_to = client_wo, contractor_wo, valid_to
    rule.billable, rule.billing_mode, rule.fixed_amount = billable, billing_mode, fixed_amount
    rule.full_clean()
    rule.save()
    return rule.pk


def list_rules(contract_id: int) -> list[dict]:
    """The contract's rules as plain dicts."""
    return [
        {
            "id": r.pk, "site_id": r.site_id, "subsystem_id": r.subsystem_id, "frequency_id": r.frequency_id,
            "scope_buildings": list(r.scope_buildings), "scope_level": r.scope_level,
            "client_wo": r.client_wo, "contractor_wo": r.contractor_wo,
            "valid_from": r.valid_from, "valid_to": r.valid_to, "billable": r.billable,
            "billing_mode": r.billing_mode, "fixed_amount": r.fixed_amount,
        }
        for r in WorkOrderRule.objects.filter(contract_id=contract_id)
    ]
