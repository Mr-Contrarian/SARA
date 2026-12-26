"""Public interface of Work Order Rules."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sara.core.models import AssetClass

from .models import WorkOrderRule
from .overlap import ranges_intersect, scopes_intersect  # noqa: F401  (re-exported)


def upsert_rule(
    *, contract_id: int, site_id: int, class_group_id: int, frequency_id: int, valid_from: date,
    scope_level1: list[str] | None = None, scope_level2: str = "", client_wo: str = "",
    contractor_wo: str = "", valid_to: date | None = None, billable: bool = True,
    billing_mode: str = "per_asset", fixed_amount: Decimal | None = None,
) -> int:
    """Create the rule, or update the one with the same site, class group, frequency, scope and
    valid_from. The rule is validated (overlap included); ValidationError on a clash. Returns its id."""
    level1 = sorted(scope_level1 or [])
    existing = [
        r for r in WorkOrderRule.objects.filter(
            site_id=site_id, class_group_id=class_group_id, frequency_id=frequency_id, valid_from=valid_from
        )
        if sorted(r.scope_level1) == level1 and r.scope_level2 == scope_level2
    ]
    rule = existing[0] if existing else WorkOrderRule(
        contract_id=contract_id, site_id=site_id, class_group_id=class_group_id,
        frequency_id=frequency_id, valid_from=valid_from,
    )
    rule.scope_level1, rule.scope_level2 = level1, scope_level2
    rule.client_wo, rule.contractor_wo, rule.valid_to = client_wo, contractor_wo, valid_to
    rule.billable, rule.billing_mode, rule.fixed_amount = billable, billing_mode, fixed_amount
    rule.full_clean()
    rule.save()
    return rule.pk


def list_rules(contract_id: int) -> list[dict]:
    """The contract's rules as plain dicts."""
    return [
        {
            "id": r.pk, "site_id": r.site_id, "class_group_id": r.class_group_id, "frequency_id": r.frequency_id,
            "scope_level1": list(r.scope_level1), "scope_level2": r.scope_level2,
            "client_wo": r.client_wo, "contractor_wo": r.contractor_wo,
            "valid_from": r.valid_from, "valid_to": r.valid_to, "billable": r.billable,
            "billing_mode": r.billing_mode, "fixed_amount": r.fixed_amount,
        }
        for r in WorkOrderRule.objects.filter(contract_id=contract_id)
    ]


def rules_matching(
    site_id: int, asset_class_id: int, frequency_id: int, level1: str, level2: str, on: date
) -> list[int]:
    """Ids of rules valid on `on` for this site and frequency whose group is the class's group or an
    ancestor of it, and whose scope contains the location (level 1 and level 2 values)."""
    group = AssetClass.objects.select_related("group").get(pk=asset_class_id).group
    group_ids = {group.pk} | {g.pk for g in group.ancestors()}
    out = []
    for r in WorkOrderRule.objects.filter(
        site_id=site_id, frequency_id=frequency_id, class_group_id__in=group_ids, valid_from__lte=on
    ).order_by("pk"):
        if r.valid_to is not None and r.valid_to < on:
            continue
        if r.scope_level1 and level1 not in r.scope_level1:
            continue
        if r.scope_level2 and r.scope_level2 != level2:
            continue
        out.append(r.pk)
    return out


def delete_site_rules(site_id: int) -> int:
    """Delete every work order rule of a site; returns the number removed."""
    count, _ = WorkOrderRule.objects.filter(site_id=site_id).delete()
    return count
