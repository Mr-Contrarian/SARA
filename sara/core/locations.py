"""Location helpers: scope nodes, renaming a level, coverage (spec 5, integrity rule 3)."""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Location

LEVELS = ("level1", "level2", "level3", "level4")


def scope_node(site_id: int, level1: str, level2: str = "") -> Location:
    """Get or create the scope node row: a level-1 node (level2 blank) or a level-2 node."""
    if not level1:
        raise ValidationError("A scope node needs a level 1 value.")
    node, _ = Location.objects.get_or_create(site_id=site_id, level1=level1, level2=level2, level3="", level4="")
    return node


def is_scope_node(location: Location) -> bool:
    """A level-1 node (levels 2 to 4 blank) or a level-2 node (levels 3 and 4 blank)."""
    return bool(location.level1) and not location.level3 and not location.level4


def covers(node: Location, location: Location) -> bool:
    """True when the location is the node or inside it (same site; the node's filled levels match)."""
    if node.site_id != location.site_id:
        return False
    if node.level1 != location.level1:
        return False
    return not node.level2 or node.level2 == location.level2


def rename_level(site_id: int, level: int, old: tuple[str, ...] | str, new: str) -> int:
    """Rename one level's value on every location row of the site whose path above it matches.

    `old` is the path from level 1 down to `level` (a tuple of texts; for level 1 a plain string is
    also accepted). Scope nodes are included. One transaction; rows are saved one at a time so each
    change is audited. Refuses a rename that would collide with an existing row. Returns rows changed.
    """
    if level not in (1, 2, 3, 4):
        raise ValidationError("Level must be 1 to 4.")
    path = (old,) if isinstance(old, str) else tuple(old)
    if len(path) != level:
        raise ValidationError(f"The old path must have {level} value(s), level 1 down to level {level}.")
    if not new:
        raise ValidationError("The new name cannot be blank.")
    if path[-1] == new:
        return 0
    with transaction.atomic():
        filters = {f"level{i}": v for i, v in enumerate(path, start=1)}
        rows = list(Location.objects.select_for_update().filter(site_id=site_id, **filters))
        field = f"level{level}"
        for row in rows:
            target = {f: getattr(row, f) for f in LEVELS}
            target[field] = new
            if Location.objects.filter(site_id=site_id, **target).exists():
                raise ValidationError(
                    f"Cannot rename: {' / '.join(p for p in target.values() if p)} already exists on this site."
                )
        for row in rows:
            setattr(row, field, new)
            row.save()
        return len(rows)
