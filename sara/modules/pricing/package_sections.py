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
