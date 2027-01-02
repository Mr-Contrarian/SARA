"""Labour classes, roles and work types as setup package sections (stage 4d brief 2)."""
from decimal import Decimal

from sara.core.package_keys import SEP, check_name, dec
from sara.core.packages import DEFINITIONS, PackageError, Provider, save_model

from .models import LabourClass, LabourRole, WorkType


def role_path(role):
    return check_name(role.labour_class.name, "labour class name") + SEP + check_name(role.name, "labour role name")


def find_role(path):
    """A labour role by `Class / Role`; used by layer 2 sections too."""
    class_name, _, name = path.rpartition(SEP)
    obj = LabourRole.objects.filter(labour_class__name=class_name, name=name).first()
    if obj is None:
        raise PackageError(f"The labour role '{path}' is not in this install.")
    return obj


def find_work_type(name):
    obj = WorkType.objects.filter(name=name).first()
    if obj is None:
        raise PackageError(f"The work type '{name}' is not in this install.")
    return obj


class LabourClasses(Provider):
    key, layer, label = "labour_classes", DEFINITIONS, "Labour classes"
    description = "The groups labour roles sit in."

    def export(self, scope=None):
        return [{"name": c.name} for c in LabourClass.objects.order_by("name")]

    def row_key(self, row):
        return row["name"]

    def write(self, row, existing, install):
        save_model(LabourClass.objects.filter(name=row["name"]).first() or LabourClass(name=row["name"]))


class LabourRoles(Provider):
    key, layer, label = "labour_roles", DEFINITIONS, "Labour roles"
    description = "Roles with default rate, minimum charge hours and cost rate."
    depends = ("labour_classes",)

    def export(self, scope=None):
        rows = [{"role": role_path(r), "default_rate": dec(r.default_rate), "min_charge_hours": dec(r.min_charge_hours),
                 "cost_rate": dec(r.cost_rate)} for r in LabourRole.objects.select_related("labour_class")]
        return sorted(rows, key=lambda r: r["role"])

    def row_key(self, row):
        return row["role"]

    def write(self, row, existing, install):
        class_name, _, name = row["role"].rpartition(SEP)
        labour_class = LabourClass.objects.filter(name=class_name).first()
        if labour_class is None:
            raise PackageError(f"The labour class '{class_name}' is not in this install.")
        obj = LabourRole.objects.filter(labour_class=labour_class, name=name).first() \
            or LabourRole(labour_class=labour_class, name=name)
        obj.default_rate = Decimal(row["default_rate"])
        obj.min_charge_hours = Decimal(row["min_charge_hours"])
        obj.cost_rate = Decimal(row["cost_rate"]) if row["cost_rate"] is not None else None
        save_model(obj)


class WorkTypes(Provider):
    key, layer, label = "work_types", DEFINITIONS, "Work types"
    description = "Time bands and their rate multiplier."

    def export(self, scope=None):
        return [{"name": w.name, "multiplier": dec(w.multiplier)} for w in WorkType.objects.order_by("name")]

    def row_key(self, row):
        return row["name"]

    def write(self, row, existing, install):
        obj = WorkType.objects.filter(name=row["name"]).first() or WorkType(name=row["name"])
        obj.multiplier = Decimal(row["multiplier"])
        save_model(obj)


# -- client layer (stage 4d brief 3): rate lines and contract labour rates ---------------------------------------------
from sara.core.package_keys import (assign, class_path, contract_key, decimal_or_none, find_class, find_contract,  # noqa: E402
                                    find_frequency, group_paths, install_client, plain, scope_client, upsert)
from sara.core.packages import CLIENT  # noqa: E402

from .models import ContractLabourRate, RateLine  # noqa: E402


class RateLines(Provider):
    key, layer, label = "rate_lines", CLIENT, "Rate lines"
    description = "Service and remedial prices per contract."
    depends = ("contracts", "class_tree", "frequencies")

    def export(self, scope=None):
        client = scope_client(scope)
        if not client:
            return []
        paths = group_paths()
        rows = [{"contract": contract_key(r.contract), "kind": r.kind, "class": class_path(r.asset_class, paths),
                 "frequency": r.frequency.code if r.frequency_id else None, "variant": r.variant,
                 **plain(r, ("unit_price", "description", "sor_code"))}
                for r in RateLine.objects.filter(contract__client=client).select_related(
                    "contract", "asset_class", "frequency")]
        return sorted(rows, key=lambda r: self.row_key(r))

    def row_key(self, row):
        return SEP.join([row["contract"], row["kind"], row["class"], row["frequency"] or "-", row["variant"] or "-"])

    def write(self, row, existing, install):
        contract = find_contract(install_client(install), row["contract"])
        asset_class = find_class(row["class"])
        frequency = find_frequency(row["frequency"]) if row["frequency"] else None
        upsert(RateLine, {"contract": contract, "kind": row["kind"], "asset_class": asset_class,
                          "frequency": frequency, "variant": row["variant"]},
               {"unit_price": Decimal(row["unit_price"]), "description": row["description"],
                "sor_code": row["sor_code"]})


class ContractLabourRates(Provider):
    key, layer, label = "contract_labour_rates", CLIENT, "Contract labour rates"
    description = "Labour rates per contract, role and work type."
    depends = ("contracts", "labour_roles", "work_types")

    def export(self, scope=None):
        client = scope_client(scope)
        if not client:
            return []
        rows = [{"contract": contract_key(r.contract), "role": role_path(r.role),
                 "work_type": r.work_type.name if r.work_type_id else None,
                 "explicit_rate": dec(r.explicit_rate) if r.explicit_rate is not None else None,
                 "rate_override": dec(r.rate_override) if r.rate_override is not None else None}
                for r in ContractLabourRate.objects.filter(contract__client=client).select_related(
                    "contract", "role__labour_class", "work_type")]
        return sorted(rows, key=lambda r: self.row_key(r))

    def row_key(self, row):
        return SEP.join([row["contract"], row["role"], row["work_type"] or "all bands"])

    def write(self, row, existing, install):
        upsert(ContractLabourRate,
               {"contract": find_contract(install_client(install), row["contract"]), "role": find_role(row["role"]),
                "work_type": find_work_type(row["work_type"]) if row["work_type"] else None},
               {"explicit_rate": decimal_or_none(row["explicit_rate"]),
                "rate_override": decimal_or_none(row["rate_override"])})


_ = assign
