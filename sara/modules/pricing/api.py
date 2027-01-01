"""Public interface of Rate Card and Labour Card."""
from __future__ import annotations

from decimal import Decimal

from .models import ContractLabourRate, LabourClass, LabourRole, RateLine, WorkType


def set_rate_line(
    *, contract_id: int, kind: str, asset_class_id: int, unit_price: Decimal, frequency_id: int | None = None,
    variant: str = "", description: str = "", sor_code: str | None = None,
) -> int:
    """Create or update the rate line keyed by contract, kind, class, frequency and variant.

    `sor_code` None leaves the stored SOR code unchanged; a string sets it (brief 11.9)."""
    key = dict(contract_id=contract_id, kind=kind, asset_class_id=asset_class_id,
               frequency_id=frequency_id, variant=variant)
    obj = RateLine.objects.filter(**key).first() or RateLine(**key)
    obj.unit_price, obj.description = unit_price, description
    if sor_code is not None:
        obj.sor_code = sor_code
    obj.full_clean()
    obj.save()
    return obj.pk


def find_rate(
    contract_id: int, kind: str, asset_class_id: int, frequency_id: int | None, variant: str = ""
) -> Decimal | None:
    """The unit price for the exact key, or None (no rate is an exception, never zero: spec 8)."""
    line = RateLine.objects.filter(
        contract_id=contract_id, kind=kind, asset_class_id=asset_class_id,
        frequency_id=frequency_id, variant=variant,
    ).first()
    return line.unit_price if line else None


def list_rate_lines(contract_id: int) -> list[dict]:
    return [
        {"kind": r.kind, "asset_class_id": r.asset_class_id, "frequency_id": r.frequency_id,
         "variant": r.variant, "unit_price": r.unit_price, "description": r.description,
         "sor_code": r.sor_code}
        for r in RateLine.objects.filter(contract_id=contract_id)
    ]


def set_labour_role(
    *, class_name: str, role_name: str, default_rate: Decimal, min_charge_hours: Decimal = Decimal("0"),
    cost_rate: Decimal | None = None,
) -> int:
    """Create or update a labour role (and its class). Returns the role id."""
    klass, _ = LabourClass.objects.get_or_create(name=class_name)
    role, _ = LabourRole.objects.get_or_create(
        labour_class=klass, name=role_name, defaults={"default_rate": default_rate}
    )
    role.default_rate, role.min_charge_hours, role.cost_rate = default_rate, min_charge_hours, cost_rate
    role.full_clean()
    role.save()
    return role.pk


def set_work_type(*, name: str, multiplier: Decimal) -> int:
    obj, _ = WorkType.objects.get_or_create(name=name, defaults={"multiplier": multiplier})
    if obj.multiplier != multiplier:
        obj.multiplier = multiplier
        obj.save()
    return obj.pk


def set_contract_labour_rate(
    *, contract_id: int, role_id: int, work_type_id: int | None = None,
    explicit_rate: Decimal | None = None, rate_override: Decimal | None = None,
) -> int:
    key = dict(contract_id=contract_id, role_id=role_id, work_type_id=work_type_id)
    obj = ContractLabourRate.objects.filter(**key).first() or ContractLabourRate(**key)
    obj.explicit_rate, obj.rate_override = explicit_rate, rate_override
    obj.full_clean()
    obj.save()
    return obj.pk


def list_labour(contract_id: int) -> dict:
    """Labour roles and the contract's labour rates, as plain dicts with names."""
    roles = [
        {"class": r.labour_class.name, "role": r.name, "default_rate": r.default_rate,
         "min_charge_hours": r.min_charge_hours, "cost_rate": r.cost_rate}
        for r in LabourRole.objects.select_related("labour_class")
    ]
    rates = [
        {"class": c.role.labour_class.name, "role": c.role.name,
         "work_type": c.work_type.name if c.work_type else None,
         "explicit_rate": c.explicit_rate, "rate_override": c.rate_override}
        for c in ContractLabourRate.objects.filter(contract_id=contract_id).select_related(
            "role__labour_class", "work_type")
    ]
    return {"roles": roles, "contract_rates": rates}


def delete_labour_class(class_name: str) -> int:
    """Delete a labour class with its roles and their contract rates. Returns how many classes went."""
    deleted, _ = LabourClass.objects.filter(name=class_name).delete()
    return 1 if deleted else 0


def find_rate_line(
    contract_id: int, kind: str, asset_class_id: int, frequency_id: int | None, variant: str = ""
) -> dict | None:
    """As find_rate, but with the rate line's id: {"id", "unit_price", "sor_code", "description"}, or None."""
    line = RateLine.objects.filter(
        contract_id=contract_id, kind=kind, asset_class_id=asset_class_id,
        frequency_id=frequency_id, variant=variant,
    ).first()
    return ({"id": line.pk, "unit_price": line.unit_price, "sor_code": line.sor_code,
             "description": line.description} if line else None)


def delete_rate_line(
    contract_id: int, kind: str, asset_class_id: int, frequency_id: int | None, variant: str = ""
) -> int:
    """Delete the rate line of the exact key; returns how many were deleted (0 or 1)."""
    deleted, _ = RateLine.objects.filter(
        contract_id=contract_id, kind=kind, asset_class_id=asset_class_id,
        frequency_id=frequency_id, variant=variant).delete()
    return deleted


def apply_rate_lines(*, contract_id: int, lines: list[dict], replace: bool = False) -> dict:
    """Write many rate lines of one contract in one transaction (the rate card import, stage 4c).

    Each line is {"kind", "asset_class_id", "frequency_id", "variant", "unit_price", "description", "sor_code"}.
    A blank description or SOR code leaves the stored one alone. With `replace`, every rate line of the contract
    whose key is not in `lines` is deleted. Every create, update and delete is audited by the model signals.
    Returns {"created", "updated", "unchanged", "removed"}."""
    from django.db import transaction

    def key_of(d):
        return (d["kind"], d["asset_class_id"], d.get("frequency_id"), d.get("variant", "") or "")

    counts = {"created": 0, "updated": 0, "unchanged": 0, "removed": 0}
    with transaction.atomic():
        existing = {(r.kind, r.asset_class_id, r.frequency_id, r.variant): r
                    for r in RateLine.objects.filter(contract_id=contract_id)}
        wanted = set()
        for d in lines:
            key = key_of(d)
            wanted.add(key)
            obj = existing.get(key)
            description = d.get("description") or ""
            sor = d.get("sor_code") or ""
            if obj is None:
                obj = RateLine(contract_id=contract_id, kind=key[0], asset_class_id=key[1], frequency_id=key[2],
                               variant=key[3], unit_price=d["unit_price"], description=description, sor_code=sor)
                obj.full_clean()
                obj.save()
                counts["created"] += 1
                continue
            same = (obj.unit_price == d["unit_price"] and (not description or obj.description == description)
                    and (not sor or obj.sor_code == sor))
            if same:
                counts["unchanged"] += 1
                continue
            obj.unit_price = d["unit_price"]
            if description:
                obj.description = description
            if sor:
                obj.sor_code = sor
            obj.full_clean()
            obj.save()
            counts["updated"] += 1
        if replace:
            for key, obj in existing.items():
                if key not in wanted:
                    obj.delete()
                    counts["removed"] += 1
    return counts
