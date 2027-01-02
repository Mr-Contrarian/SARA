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
