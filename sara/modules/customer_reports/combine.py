"""Turning source values into cell text (stage 4a7): list-valued sources joined by the column's own rules.

The code supplies plain values (a list for a multi-valued source); what joins them, and what is put around them,
is data on the template column or header cell (`join_with`, `skip_blanks`, `remove_repeats`).
"""
from __future__ import annotations

from . import rows

DEFAULT_JOIN = "; "


def is_list(value) -> bool:
    return isinstance(value, (list, tuple))


def join_list(values, join_with, skip_blanks=True, remove_repeats=True) -> str:
    """Join the items of a list value: blanks skipped and repeats removed (first kept) as asked."""
    join = DEFAULT_JOIN if join_with is None else join_with
    out: list[str] = []
    for t in (rows.text_of(v) for v in values):
        if skip_blanks and not t.strip():
            continue
        if remove_repeats and t in out:
            continue
        out.append(t)
    return join.join(out)


def render(value, join_with=None, skip_blanks=True, remove_repeats=True):
    """A list value as joined text; any other value unchanged (dates and numbers keep their type)."""
    if is_list(value):
        return join_list(value, join_with, skip_blanks, remove_repeats)
    return value


# ---- combined columns and header cells (4a7 brief 2) ----

PART_KEYS = {"source", "fixed", "before", "after", "join"}
COMBINED_TEXT_ONLY = "A combined column or cell is text only; set its type to text."
COMBINED_NOT_BOTH = "A combined column takes its value from its parts: clear the source and the fixed text, or remove the parts."
NO_PARTS = "A combined column needs at least one part."


def check_parts(parts, is_valid_source) -> str:
    """'' when `parts` is a valid parts list, else a message fit to show. `is_valid_source(key)` says whether the
    template kind offers the source."""
    if not isinstance(parts, list) or not parts:
        return NO_PARTS
    for n, part in enumerate(parts, 1):
        if not isinstance(part, dict) or set(part) - PART_KEYS or any(not isinstance(v, str) for v in part.values()):
            return f"Part {n} is not a source or fixed text with before and after text."
        source, fixed = part.get("source", ""), part.get("fixed", "")
        if source and fixed:
            return f"Part {n} is either a source or fixed text, not both."
        if not source and not fixed:
            return f"Part {n} has neither a source nor fixed text."
        if source and not is_valid_source(source):
            return f"Part {n}: '{source}' is not a source of this template."
    return ""


def tidy_parts(parts: list[dict]) -> list[dict]:
    """Stored form: only the keys that carry something."""
    return [{k: v for k, v in p.items() if v != "" and k in PART_KEYS} for p in parts]


def part_text(part: dict, values: dict) -> str:
    """One part's text for a row (or the header): its fixed text, or its source value (a list joined by the
    part's own Join with, blanks skipped, repeats removed)."""
    if part.get("fixed"):
        return part["fixed"]
    key = part.get("source", "")
    if key == "location_path":
        join = part.get("join") or rows.DEFAULT_PATH_JOIN
        return rows.location_path(values, True, join, join)
    value = render(values.get(key, ""), part.get("join"))
    return rows.text_of(value)


def combined(parts: list[dict], values: dict, join_with=None, skip_blanks=True) -> str:
    """The parts in order, each with its before and after text, joined. With Skip blanks a blank part leaves out its
    before and after text too, so no separator is doubled."""
    join = DEFAULT_JOIN if join_with is None else join_with
    pieces = []
    for part in parts:
        text = part_text(part, values)
        if not text.strip():
            if skip_blanks:
                continue
            text = ""
        pieces.append(f"{part.get('before', '')}{text}{part.get('after', '')}")
    return join.join(pieces)
