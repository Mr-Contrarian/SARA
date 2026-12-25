"""Containers (spec 5a.4): suggested parents, bulk accept, contents and barcode search."""
from django.core.exceptions import ValidationError
from django.db import transaction

from .fields import field_for_role
from .models import Asset


def _barcode_key():
    field = field_for_role("barcode")
    return field.key if field else None


def _barcode_of(asset, key):
    v = (asset.values or {}).get(key, "") if key else ""
    return str(v or "")


def contents(container):
    """Every asset below the container at any depth, sorted by asset ref."""
    found, frontier = {}, [container.pk]
    while frontier:
        kids = Asset.objects.filter(parent_id__in=frontier).exclude(pk__in=list(found) + [container.pk])
        fresh = {a.pk: a for a in kids}
        found.update(fresh)
        frontier = list(fresh)
    return sorted(found.values(), key=lambda a: a.asset_ref)


def suggest_parents(asset):
    """Active containers on the asset's site at the deepest location path that has any (spec 5a.4)."""
    path = asset.location.path()
    excluded = {asset.pk} | {a.pk for a in contents(asset)} if asset.pk else set()
    candidates = [
        c for c in Asset.objects.filter(
            site_id=asset.site_id, status=Asset.Status.ACTIVE, asset_class__container=True
        ).select_related("location", "asset_class")
        if c.pk not in excluded
    ]
    key = _barcode_key()
    for n in range(len(path), 0, -1):
        matches = [c for c in candidates if c.location.path() == path[:n]]
        if matches:
            return sorted(matches, key=lambda c: (_barcode_of(c, key), c.asset_ref))
    return []


def accept_suggestions(asset_ids):
    """Set the parent on each listed asset that has none and exactly one suggestion. Returns the count set."""
    done = 0
    for asset in Asset.objects.filter(pk__in=asset_ids, parent__isnull=True).select_related("location"):
        suggestions = suggest_parents(asset)
        if len(suggestions) != 1:
            continue
        asset.parent = suggestions[0]
        try:
            with transaction.atomic():
                asset.full_clean()
                asset.save()
        except ValidationError:
            continue
        done += 1
    return done


def find_by_barcode(client_id, barcode):
    """The client's active asset with this barcode (case-insensitive); a container is followed by its contents."""
    key = _barcode_key()
    wanted = (barcode or "").strip()
    if not key or not wanted:
        return []
    matches = list(
        Asset.objects.filter(
            site__contract__client_id=client_id, status=Asset.Status.ACTIVE, **{f"values__{key}__iexact": wanted}
        ).select_related("asset_class").order_by("asset_ref")
    )
    out = []
    for asset in matches:
        out.append(asset)
        if asset.asset_class.container:
            out.extend(a for a in contents(asset) if a not in matches and a not in out)
    return out
