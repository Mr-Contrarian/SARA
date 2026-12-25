"""Public interface of Return Review (stage 3 fills this in)."""
from __future__ import annotations

from .models import RoundResult


def result_values() -> list[str]:
    """The result values of spec 7.3, in dropdown order."""
    return [value for value, _ in RoundResult.Result.choices]
