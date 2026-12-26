"""Overlap rules for work order rules (spec 6.3), as pure functions so they can be property-tested."""
from __future__ import annotations

from datetime import date

from sara.core.locations import covers


def ranges_intersect(from_a: date, to_a: date | None, from_b: date, to_b: date | None) -> bool:
    """Closed date ranges; a None end is open-ended."""
    a_before_b_ends = to_b is None or from_a <= to_b
    b_before_a_ends = to_a is None or from_b <= to_a
    return a_before_b_ends and b_before_a_ends


def scopes_intersect(nodes_a, nodes_b) -> bool:
    """Scopes are lists of scope nodes (core Location rows); an empty list means the whole site.

    Two scopes intersect when some node of one covers some node of the other (core `covers`),
    so two level-2 nodes under one building with different values do not intersect.
    """
    if not nodes_a or not nodes_b:
        return True
    return any(covers(a, b) or covers(b, a) for a in nodes_a for b in nodes_b)


def groups_related(group_a_id: int, ancestor_ids_a, group_b_id: int, ancestor_ids_b) -> bool:
    """True when the groups are the same or one is an ancestor of the other (spec 6.3)."""
    return group_a_id == group_b_id or group_a_id in set(ancestor_ids_b) or group_b_id in set(ancestor_ids_a)
