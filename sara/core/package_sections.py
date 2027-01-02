"""The layer 1 (definitions) sections core owns (stage 4d brief 2): class tree, value lists, fields, frequencies and
severity scale presets. Rows are written by natural key (paths, keys, codes); never by database id.
"""
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import (AssetClass, AssetClassAlias, ClassGroup, Field, Frequency, SeverityLevel, SeverityScale,
                     ValueList, ValueListGroup, ValueListItem)
from .package_keys import SEP, class_path, find_class, find_frequency, find_group, find_value_list, group_paths
from .packages import DEFINITIONS, PackageError, Provider, save_model


def _depth_sort(paths):
    return sorted(paths, key=lambda p: (p.count(SEP), p))


class ClassTree(Provider):
    """Groups at any depth, then classes with their flags and aliases."""

    key, layer, label = "class_tree", DEFINITIONS, "Class tree"
    description = "Subsystems, groups and asset classes, with aliases and flags."

    def export(self, scope=None):
        paths = group_paths()
        rows = [{"kind": "group", "path": paths[g.pk], "order": g.order} for g in ClassGroup.objects.all()]
        rows.sort(key=lambda r: (r["path"].count(SEP), r["path"]))
        classes = [
            {"kind": "class", "path": class_path(c, paths), "requires_barcode": c.requires_barcode,
             "container": c.container, "billable": c.billable, "rate_variant_required": c.rate_variant_required,
             "aliases": c.alias_list}
            for c in AssetClass.objects.prefetch_related("aliases")
        ]
        classes.sort(key=lambda r: r["path"])
        return rows + classes

    def row_key(self, row):
        return f"{row['kind']}: {row['path']}"

    def row_label(self, row):
        return row["path"]

    def write(self, row, existing, install):
        if row["kind"] == "group":
            parent_path, _, name = row["path"].rpartition(SEP)
            parent = find_group(parent_path) if parent_path else None
            obj = ClassGroup.objects.filter(parent=parent, name=name).first() or ClassGroup(parent=parent, name=name)
            obj.order = row["order"]
            save_model(obj)
            return
        group_path, _, name = row["path"].rpartition(SEP)
        group = find_group(group_path)
        obj = AssetClass.objects.filter(group=group, name=name).first() or AssetClass(group=group, name=name)
        for f in ("requires_barcode", "container", "billable", "rate_variant_required"):
            setattr(obj, f, row[f])
        save_model(obj)
        have = {a.lower() for a in obj.alias_list}
        for alias in row.get("aliases", []):
            if alias.lower() not in have:
                save_model(AssetClassAlias(asset_class=obj, alias=alias), validate=False)  # save() runs its own clean


class ValueListGroups(Provider):
    key, layer, label = "value_list_groups", DEFINITIONS, "Value list groups"
    description = "The folders value lists sit in."

    def export(self, scope=None):
        return [{"name": g.name, "order": g.order} for g in ValueListGroup.objects.order_by("name")]

    def row_key(self, row):
        return row["name"]

    def write(self, row, existing, install):
        obj = ValueListGroup.objects.filter(name=row["name"]).first() or ValueListGroup(name=row["name"])
        obj.order = row["order"]
        save_model(obj)


def _stamp(value):
    return value.isoformat() if value else None


class ValueLists(Provider):
    key, layer, label = "value_lists", DEFINITIONS, "Value lists and items"
    description = "Lists with their items in order; retired items stay retired."
    depends = ("value_list_groups",)

    def export(self, scope=None):
        out = []
        for vl in ValueList.objects.select_related("group").order_by("key"):
            items = [{"value": i.value, "order": i.order, "retired_at": _stamp(i.retired_at)}
                     for i in vl.items.order_by("order", "id")]
            out.append({"key": vl.key, "name": vl.name, "group": vl.group.name, "active": vl.active, "items": items})
        return out

    def row_key(self, row):
        return row["key"]

    def write(self, row, existing, install):
        group = ValueListGroup.objects.filter(name=row["group"]).first()
        if group is None:
            raise PackageError(f"The value list group '{row['group']}' is not in this install.")
        obj = ValueList.objects.filter(key=row["key"]).first() or ValueList(key=row["key"])
        obj.name, obj.group, obj.active = row["name"], group, row["active"]
        save_model(obj)
        have = {i.value: i for i in obj.items.all()}
        for item in row["items"]:
            it = have.get(item["value"]) or ValueListItem(value_list=obj, value=item["value"])
            it.order = item["order"]
            it.retired_at = parse_datetime(item["retired_at"]) if item["retired_at"] else None
            if it.retired_at is not None and timezone.is_naive(it.retired_at):
                it.retired_at = timezone.make_aware(it.retired_at)
            save_model(it)


class Fields(Provider):
    key, layer, label = "fields", DEFINITIONS, "Fields"
    description = "The field library: type, value list, role, where it applies, who sees it."
    depends = ("class_tree", "value_lists")

    def export(self, scope=None):
        paths = group_paths()
        out = []
        for f in Field.objects.select_related("value_list").prefetch_related("applies_to_groups", "applies_to_classes"):
            out.append({
                "key": f.key, "label": f.label, "type": f.type, "value_list": f.value_list.key if f.value_list_id else None,
                "role": f.role, "groups": sorted(paths[g.pk] for g in f.applies_to_groups.all()),
                "classes": sorted(class_path(c, paths) for c in f.applies_to_classes.all()),
                "unique": f.unique, "audience": f.audience, "active": f.active, "order": f.order, "help_text": f.help_text,
                "capture_on_site": f.capture_on_site, "capture_rule": f.capture_rule,
            })
        return sorted(out, key=lambda r: r["key"])

    def row_key(self, row):
        return row["key"]

    def write(self, row, existing, install):
        obj = Field.objects.filter(key=row["key"]).first() or Field(key=row["key"])
        for f in ("label", "type", "role", "unique", "audience", "active", "order", "help_text"):
            setattr(obj, f, row[f])
        obj.capture_on_site = bool(row.get("capture_on_site", False))  # absent in packages made before 4a9
        obj.capture_rule = row.get("capture_rule", "every")  # absent in packages made before 4a12
        obj.value_list = find_value_list(row["value_list"]) if row["value_list"] else None
        groups = [find_group(p) for p in row["groups"]]
        classes = [find_class(p) for p in row["classes"]]
        if obj.role == Field.Role.SITE_REF and (groups or classes):
            raise PackageError("The site asset ref must apply to every class.")
        save_model(obj)
        obj.applies_to_groups.set(groups)
        obj.applies_to_classes.set(classes)


class Frequencies(Provider):
    key, layer, label = "frequencies", DEFINITIONS, "Frequencies"
    description = "Service frequencies and their length in months."

    def export(self, scope=None):
        return [{"code": f.code, "months": f.months} for f in Frequency.objects.order_by("months", "code")]

    def row_key(self, row):
        return row["code"]

    def write(self, row, existing, install):
        obj = Frequency.objects.filter(code=row["code"]).first() or Frequency(code=row["code"])
        obj.months = row["months"]
        save_model(obj)


class SeverityPresets(Provider):
    key, layer, label = "severity_presets", DEFINITIONS, "Severity scale presets"
    description = "The shipped read-only scales a contract copies from. A contract's own scale goes with the contract."

    def export(self, scope=None):
        out = []
        for s in SeverityScale.objects.filter(is_preset=True).order_by("name"):
            levels = [{"rank": lv.rank, "name": lv.name, "description": lv.description,
                       "target_response_hours": lv.target_response_hours, "colour": lv.colour}
                      for lv in s.levels.order_by("rank")]
            out.append({"name": s.name, "levels": levels})
        return out

    def row_key(self, row):
        return row["name"]

    def write(self, row, existing, install):
        scale = SeverityScale.objects.filter(is_preset=True, name=row["name"]).first() \
            or SeverityScale(is_preset=True, name=row["name"])
        save_model(scale)
        have = {lv.rank: lv for lv in scale.levels.all()}
        for lv in row["levels"]:
            obj = have.get(lv["rank"]) or SeverityLevel(scale=scale, rank=lv["rank"])
            for f in ("name", "description", "target_response_hours", "colour"):
                setattr(obj, f, lv[f])
            save_model(obj)
