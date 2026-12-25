"""Public interface of Sheet Designer and Round Generator (stage 2 fills this in)."""
from __future__ import annotations

from .models import TemplateField


def catalogue_keys() -> list[str]:
    """The fixed field catalogue of spec 7: the only keys a template field may use."""
    return [key for key, _ in TemplateField.Key.choices]
