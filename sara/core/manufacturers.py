"""The manufacturer register: asset counts, merge, rename and mark reviewed (spec 5, 13 stage 4b).

Asset values keep the make's name as text (no foreign key), so merge and rename rewrite that text on the
assets. Each action writes one audit entry that describes the whole change (audit.single_entry).
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count

from . import audit
from .fields import field_for_role
from .models import Asset, Manufacturer, ManufacturerAlias


def _make_key():
    field = field_for_role("manufacturer")
    return field.key if field else None


def asset_counts():
    """{lower-case make name: number of assets that carry it}, in one query."""
    key = _make_key()
    if not key:
        return {}
    rows = Asset.objects.values(f"values__{key}").annotate(n=Count("pk"))
    out = {}
    for row in rows:
        name = row[f"values__{key}"]
        if isinstance(name, str) and name.strip():
            out[name.strip().lower()] = out.get(name.strip().lower(), 0) + row["n"]
    return out


def asset_count(manufacturer):
    return asset_counts().get(manufacturer.name.strip().lower(), 0)


def _assets_of(name):
    key = _make_key()
    if not key:
        return Asset.objects.none()
    return Asset.objects.filter(**{f"values__{key}__iexact": name.strip()})


def _rewrite(name, new_name):
    """Set the make on every asset that carries `name` (any case) to `new_name`; returns how many."""
    key = _make_key()
    moved = 0
    for asset in _assets_of(name):
        values = dict(asset.values or {})
        values[key] = new_name
        Asset.objects.filter(pk=asset.pk).update(values=values)
        moved += 1
    return moved


def _snap(m):
    return {"id": m.pk, "name": m.name, "needs_review": m.needs_review, "aliases": m.alias_list}


def mark_reviewed(manufacturers):
    """Clear needs review on each make (an ordinary audited save each). Returns how many were flagged."""
    n = 0
    for m in manufacturers:
        if m.needs_review:
            m.needs_review = False
            m.save()
            n += 1
    return n


def rename(manufacturer, new_name):
    """Fix the spelling. The old spelling is kept as an alias and the assets follow. ValidationError on a clash."""
    new_name = (new_name or "").strip()
    if not new_name:
        raise ValidationError({"name": "A name cannot be blank."})
    old = manufacturer.name
    if new_name == old:
        raise ValidationError({"name": "That is already the name."})
    other = Manufacturer.objects.filter(name__iexact=new_name).exclude(pk=manufacturer.pk).first()
    if other is not None:
        raise ValidationError({"name": f"'{new_name}' is already a name or alias of {other.name}."})
    clash = ManufacturerAlias.objects.filter(alias__iexact=new_name).exclude(
        manufacturer=manufacturer).select_related("manufacturer").first()
    if clash is not None:
        raise ValidationError({"name": f"'{new_name}' is already a name or alias of {clash.manufacturer.name}."})
    before = _snap(manufacturer)
    with transaction.atomic(), audit.single_entry():
        ManufacturerAlias.objects.filter(manufacturer=manufacturer, alias__iexact=new_name).delete()
        moved = _rewrite(old, new_name)
        manufacturer.name = new_name
        manufacturer.save()
        if old.strip().lower() != new_name.lower():  # a change of case only needs no alias
            ManufacturerAlias.objects.create(manufacturer=manufacturer, alias=old)
        after = {**_snap(manufacturer), "renamed_from": old, "assets_updated": moved}
    audit.write_entry("update", manufacturer, before, after)
    return moved


def merge(source, target, remember=True):
    """Move the source's assets (and aliases) to the target and delete the source.

    `remember`: the source's name becomes an alias of the target. Returns the number of assets moved."""
    if source.pk == target.pk:
        raise ValidationError("Choose a different make to merge into.")
    before = _snap(source)
    name = source.name
    with transaction.atomic(), audit.single_entry():
        moved = _rewrite(name, target.name)
        ManufacturerAlias.objects.filter(manufacturer=source).update(manufacturer=target)
        source.delete()  # the name must be free before it can become an alias of the target
        if remember and name.strip().lower() != target.name.strip().lower():
            ManufacturerAlias.objects.create(manufacturer=target, alias=name)
    audit.write_entry("delete", source, {**before, "merged_into": {"id": target.pk, "name": target.name},
                                         "assets_moved": moved, "remembered": bool(remember)}, None)
    return moved
