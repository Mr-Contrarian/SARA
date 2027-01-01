"""Asset register filters shared by the Asset Register report and the customer template fill (stage 4a5-2 brief 6).

One place so the page, the Excel export and the template fill keep the same rows. Filters combine (all must hold).
Make, model and text match case-blind, as a substring; the barcode is `any`, `has` one or `blank`."""
from __future__ import annotations

from .models import AssetClass, ClassGroup, Field

BARCODE_CHOICES = [("", "Any"), ("has", "Has one"), ("blank", "Blank")]
PARAMS = ("class", "make", "model", "barcode", "q")


def parse(source) -> dict:
    """The filters from request parameters (`class`, `make`, `model`, `barcode`, `q`): {} when none is set."""
    try:
        class_id = int(source.get("class", "") or 0) or None
    except (TypeError, ValueError):
        class_id = None
    barcode = source.get("barcode", "")
    out = {"class_id": class_id, "make": (source.get("make") or "").strip(), "model": (source.get("model") or "").strip(),
           "barcode": barcode if barcode in ("has", "blank") else "", "q": (source.get("q") or "").strip()}
    return {k: v for k, v in out.items() if v}


def class_choices(group_id=None) -> list[tuple[str, str]]:
    """[(class id, `Subsystem / Class`)] for the classes of the chosen group (and below), else all."""
    groups = {g.pk: g for g in ClassGroup.objects.all()}

    def root(g):
        seen = {g.pk}
        while g.parent_id and g.parent_id in groups and g.parent_id not in seen:
            seen.add(g.parent_id)
            g = groups[g.parent_id]
        return g

    qs = AssetClass.objects.select_related("group")
    if group_id and group_id in groups:
        qs = qs.filter(group_id__in={group_id} | groups[group_id].descendant_ids())
    return sorted(((str(c.pk), f"{root(c.group).name} / {c.name}") for c in qs), key=lambda x: x[1].lower())


def _keys() -> dict[str, str]:
    keys: dict[str, str] = {}
    for f in Field.objects.filter(active=True).order_by("order", "key"):
        if f.role and f.role not in keys:
            keys[f.role] = f.key
    return keys


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def apply(assets, filters: dict):
    """The assets (model instances) that pass every filter. One pass in memory; no queries."""
    if not filters:
        return list(assets)
    keys = _keys()

    def val(a, role):
        return _text((a.values or {}).get(keys.get(role, "\0")))

    make, model, q = filters.get("make", "").lower(), filters.get("model", "").lower(), filters.get("q", "").lower()
    out = []
    for a in assets:
        if filters.get("class_id") and a.asset_class_id != filters["class_id"]:
            continue
        if make and make not in val(a, "manufacturer").lower():
            continue
        if model and model not in val(a, "model").lower():
            continue
        has_barcode = bool(val(a, "barcode"))
        if (filters.get("barcode") == "has" and not has_barcode) or (filters.get("barcode") == "blank" and has_barcode):
            continue
        if q and not any(q in s.lower() for s in (
                a.asset_ref, val(a, "site_ref"), val(a, "description"), val(a, "serial"))):
            continue
        out.append(a)
    return out
