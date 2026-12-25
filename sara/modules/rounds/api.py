"""Public interface of Sheet Designer and Round Generator (stage 2 fills this in)."""
from __future__ import annotations

from .models import TemplateField, WorkbookCopy


def catalogue_keys() -> list[str]:
    """The fixed field catalogue of spec 7: the only keys a template field may use."""
    return [key for key, _ in TemplateField.Key.choices]


def create_copy(round_id: int, copy_number: int) -> int:
    """Create a workbook copy of a round (issued, version 1). Returns its id.

    Used by other modules' tests and by later stages' services; one copy number per round.
    """
    copy = WorkbookCopy(round_id=round_id, copy_number=copy_number)
    copy.full_clean()
    copy.save()
    return copy.pk
