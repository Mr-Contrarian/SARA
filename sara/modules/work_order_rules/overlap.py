"""Overlap rules for work order rules (spec 6.3), as pure functions so they can be property-tested."""
from __future__ import annotations

from datetime import date


def ranges_intersect(from_a: date, to_a: date | None, from_b: date, to_b: date | None) -> bool:
    """Closed date ranges; a None end is open-ended."""
    a_before_b_ends = to_b is None or from_a <= to_b
    b_before_a_ends = to_a is None or from_b <= to_a
    return a_before_b_ends and b_before_a_ends


def scopes_intersect(buildings_a, level_a: str, buildings_b, level_b: str) -> bool:
    """An empty building list means the whole site. Two rules scoped to the same single building
    with different non-blank levels do not intersect; any shared building otherwise does."""
    a, b = set(buildings_a), set(buildings_b)
    if not a or not b:
        return True
    if not a & b:
        return False
    if len(a) == 1 and len(b) == 1 and level_a and level_b and level_a != level_b:
        return False
    return True
