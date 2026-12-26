"""The technician's side of the round trip: edit a SARA workbook the way Excel would let them.

Only unlocked cells can be written (the sheets are protected), everything else raises, so a scenario
can never "cheat" by changing a cell a technician cannot touch. openpyxl keeps protection,
validations and defined names, so the saved file is what Excel would have written.
"""
from __future__ import annotations

import io
from datetime import date

from openpyxl import load_workbook

FIRST_ROW = 3


class LockedCell(Exception):
    """The action tried to write a cell the sheet protection locks."""


def _columns(ws) -> dict[str, int]:
    return {c.value: c.column for c in ws[1] if c.value}


def _row_of(ws, ref: str | None, blank: int | None) -> int:
    if ref is not None:
        for r in range(FIRST_ROW, ws.max_row + 1):
            if ws.cell(row=r, column=1).value == ref:
                return r
        raise KeyError(f"{ref} is not on sheet {ws.title}")
    seen = 0
    for r in range(FIRST_ROW, ws.max_row + 1):
        if not ws.cell(row=r, column=1).value:
            seen += 1
            if seen == blank:
                return r
    raise KeyError(f"sheet {ws.title} has no blank row number {blank}")


def fill(xlsx_bytes: bytes, actions: list[dict]) -> bytes:
    """Apply `actions` and return the saved workbook.

    An action is {"sheet": name, "ref": asset ref | "blank": n (the n-th blank row), "set": {key: value}}.
    Keys are the hidden row-1 column keys; a date value is written as a date."""
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    for act in actions:
        ws = wb[act["sheet"]]
        cols = _columns(ws)
        row = _row_of(ws, act.get("ref"), act.get("blank"))
        for key, value in act["set"].items():
            cell = ws.cell(row=row, column=cols[key])
            if ws.protection.sheet and cell.protection.locked:
                raise LockedCell(f"{act['sheet']}!{cell.coordinate} ({key}) is locked")
            cell.value = value
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def today() -> date:
    return date.today()
