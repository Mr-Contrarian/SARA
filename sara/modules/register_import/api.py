"""Public interface of Import register (used by the demo reset)."""
from __future__ import annotations

from . import reader
from .models import ImportRun

MAX_ROWS = reader.MAX_ROWS


def check_name(file_name: str) -> None:
    """ValidationError unless the name ends .xlsx or .xlsm."""
    reader.check_name(file_name)


def sheet_names(data: bytes) -> list[str]:
    return reader.sheet_names(data)


def read(data: bytes, sheet: str, heading_row: int):
    """One sheet as reader.SheetData (headings, rows of Row(number, cells, unsaved)); see reader.read."""
    return reader.read(data, sheet, heading_row)


def text(value):
    """A cell value as the text the import compares: see reader.text."""
    return reader.text(value)


def delete_site_runs(site_id: int) -> dict:
    """Delete every import run of the site, uploaded files included, and the classes those runs created
    that nothing uses any more. Runs go before the site (ImportRun.site is PROTECT); mappings stay.
    Returns {"runs": n, "classes": n}."""
    from sara.core.models import Asset, AssetClass

    runs = list(ImportRun.objects.filter(site_id=site_id))
    class_ids = {pk for run in runs for pk in (run.created_class_ids or [])}
    for run in runs:
        if run.file:
            run.file.delete(save=False)
        run.delete()
    removed = 0
    for cls in AssetClass.objects.filter(pk__in=class_ids):
        if not Asset.objects.filter(asset_class=cls).exists():
            cls.delete()
            removed += 1
    return {"runs": len(runs), "classes": removed}
