"""Public interface of Quote Builder (stage 4 fills this in)."""
from __future__ import annotations

from .models import Quote


def quote_statuses() -> list[str]:
    """Quote statuses of spec 8c.4."""
    return [value for value, _ in Quote.Status.choices]
