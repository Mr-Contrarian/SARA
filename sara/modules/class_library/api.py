"""Public interface of Class Library. Other modules use only this file and events.py."""
from __future__ import annotations

from .models import TaskList


def set_task_list(asset_class_id: int, frequency_id: int, tasks: list[str]) -> int:
    """Create or replace the task list for (asset class, frequency). Returns its id."""
    obj, _ = TaskList.objects.get_or_create(
        asset_class_id=asset_class_id, frequency_id=frequency_id, defaults={"tasks": list(tasks)}
    )
    if obj.tasks != list(tasks):
        obj.tasks = list(tasks)
    obj.full_clean()
    obj.save()
    return obj.pk


def get_task_list(asset_class_id: int, frequency_id: int) -> list[str] | None:
    """The ordered tasks, or None when no list exists for the pair."""
    row = TaskList.objects.filter(asset_class_id=asset_class_id, frequency_id=frequency_id).first()
    return list(row.tasks) if row else None


def list_task_lists(asset_class_ids: list[int]) -> list[dict]:
    """Task lists of the given classes as dicts with asset_class_id, frequency_id, tasks."""
    rows = TaskList.objects.filter(asset_class_id__in=asset_class_ids)
    return [
        {"asset_class_id": r.asset_class_id, "frequency_id": r.frequency_id, "tasks": list(r.tasks)}
        for r in rows.order_by("asset_class_id", "frequency__months")
    ]
