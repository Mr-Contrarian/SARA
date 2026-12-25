"""Public interface of Class Library. Other modules use only this file and events.py."""
from __future__ import annotations

from django.core.exceptions import ValidationError

from .models import TaskList


def set_task_list(asset_class_id: int, frequency_id: int, tasks: list[str]) -> int:
    """Create or replace the task list for (asset class, frequency). Returns its id."""
    if not isinstance(tasks, (list, tuple)):
        raise ValidationError({"tasks": "Tasks must be a list of text."})
    obj = TaskList.objects.filter(asset_class_id=asset_class_id, frequency_id=frequency_id).first() or TaskList(
        asset_class_id=asset_class_id, frequency_id=frequency_id
    )
    obj.tasks = list(tasks)
    obj.full_clean()  # validate before any write: a bad list must never be stored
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
