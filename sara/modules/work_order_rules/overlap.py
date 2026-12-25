"""Overlap rules for work order rules (spec 6.3), as pure functions so they can be property-tested."""
from __future__ import annotations

from datetime import date


def ranges_intersect(from_a: date, to_a: date | None, from_b: date, to_b: date | None) -> bool:
    """Closed date ranges; a None end is open-ended."""
    a_before_b_ends = to_b is None or from_a <= to_b
    b_before_a_ends = to_a is None or from_b <= to_a
    return a_before_b_ends and b_before_a_ends


def scopes_intersect(level1_a, level2_a: str, level1_b, level2_b: str) -> bool:
    """An empty level-1 list means the whole site. Two rules scoped to the same single level-1 value
    with different non-blank level-2 values do not intersect; any shared level-1 value otherwise does."""
    a, b = set(level1_a), set(level1_b)
    if not a or not b:
        return True
    if not a & b:
        return False
    if len(a) == 1 and len(b) == 1 and level2_a and level2_b and level2_a != level2_b:
        return False
    return True


def groups_related(group_a_id: int, ancestor_ids_a, group_b_id: int, ancestor_ids_b) -> bool:
    """True when the groups are the same or one is an ancestor of the other (spec 6.3)."""
    return group_a_id == group_b_id or group_a_id in set(ancestor_ids_b) or group_b_id in set(ancestor_ids_a)
