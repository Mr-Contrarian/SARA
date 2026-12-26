"""Public interface of Class Library. Other modules use only this file and events.py."""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from .models import TaskList


def set_task_list(asset_class_id: int, frequency_id: int, tasks: list[str], site_id: int | None = None) -> int:
    """Create or replace the list for (asset class, frequency) of a site, or the preset when site_id is None.

    Returns its id."""
    if not isinstance(tasks, (list, tuple)):
        raise ValidationError({"tasks": "Tasks must be a list of text."})
    obj = TaskList.objects.filter(
        asset_class_id=asset_class_id, frequency_id=frequency_id, site_id=site_id
    ).first() or TaskList(asset_class_id=asset_class_id, frequency_id=frequency_id, site_id=site_id)
    obj.tasks = list(tasks)
    obj.full_clean()  # validate before any write: a bad list must never be stored
    obj.save()
    return obj.pk


def get_task_list(asset_class_id: int, frequency_id: int, site_id: int | None = None) -> list[str] | None:
    """The site's list; when the site has none, the preset; None when neither exists."""
    if site_id is not None:
        row = TaskList.objects.filter(
            asset_class_id=asset_class_id, frequency_id=frequency_id, site_id=site_id
        ).first()
        if row:
            return list(row.tasks)
    row = TaskList.objects.filter(asset_class_id=asset_class_id, frequency_id=frequency_id, site__isnull=True).first()
    return list(row.tasks) if row else None


def copy_presets_to_site(site_id: int) -> int:
    """Copy every preset the site lacks, setting source_preset. Existing site lists are never overwritten.

    Returns how many lists were created."""
    have = set(TaskList.objects.filter(site_id=site_id).values_list("asset_class_id", "frequency_id"))
    made = 0
    with transaction.atomic():
        for preset in TaskList.objects.filter(site__isnull=True).order_by("pk"):
            if (preset.asset_class_id, preset.frequency_id) in have:
                continue
            TaskList.objects.create(
                asset_class_id=preset.asset_class_id, frequency_id=preset.frequency_id, site_id=site_id,
                source_preset=preset, tasks=list(preset.tasks),
            )
            made += 1
    return made


def list_task_lists(asset_class_ids: list[int], site_id: int | None = None) -> list[dict]:
    """One dict per (class, frequency): asset_class_id, frequency_id, tasks, source ("site" or "preset").

    A site's own list wins over the preset. Without a site only presets are listed."""
    scope = Q(site__isnull=True) if site_id is None else Q(site__isnull=True) | Q(site_id=site_id)
    rows = TaskList.objects.filter(asset_class_id__in=asset_class_ids).filter(scope)
    chosen: dict[tuple[int, int], TaskList] = {}
    for row in rows.order_by("asset_class_id", "frequency__months", "site_id"):
        key = (row.asset_class_id, row.frequency_id)
        if key not in chosen or row.site_id is not None:  # a site row replaces the preset for its pair
            chosen[key] = row
    return [
        {
            "asset_class_id": r.asset_class_id, "frequency_id": r.frequency_id, "tasks": list(r.tasks),
            "source": "site" if r.site_id else "preset",
        }
        for r in chosen.values()
    ]


def delete_site_task_lists(site_id: int) -> int:
    """Delete every list of one site (presets are untouched). Returns how many. Used when a site is reset."""
    count, _ = TaskList.objects.filter(site_id=site_id).delete()
    return count
