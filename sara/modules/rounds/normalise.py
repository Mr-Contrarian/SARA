"""workbook_to_json: the normaliser of spec 11b.3 (stage 2 brief, section 6).

Reads a workbook into plain, stable data: the golden files and Stage 3 both rely on it.
Asset refs become @1, @2, ... in order of first appearance, row checksums become #, and
round_id becomes @round, so the output does not depend on the database it came from.
"""
from __future__ import annotations

import io
import re

from django.core.exceptions import ValidationError
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

REF_RE = re.compile(r"^A\d{6}$")
CHECKSUM_RE = re.compile(r"^[0-9a-f]{16}$")
PROTECTION_FLAGS = [
    "sheet", "objects", "scenarios", "formatCells", "formatColumns", "formatRows", "insertColumns",
    "insertRows", "insertHyperlinks", "deleteColumns", "deleteRows", "selectLockedCells", "sort",
    "autoFilter", "pivotTables", "selectUnlockedCells",
]
DROPPED_META = ("generated_at", "checksum")


def _ranges(coords):
    """Collapse (row, col) cells into column-wise runs such as 'D3:D102'."""
    by_col: dict[int, list[int]] = {}
    for r, c in coords:
        by_col.setdefault(c, []).append(r)
    out = []
    for c in sorted(by_col):
        rows = sorted(by_col[c])
        start = prev = rows[0]
        for r in rows[1:] + [None]:
            if r is not None and r == prev + 1:
                prev = r
                continue
            letter = get_column_letter(c)
            out.append(f"{letter}{start}" if start == prev else f"{letter}{start}:{letter}{prev}")
            if r is not None:
                start = prev = r
    return out


def _columns(ws):
    widths, hidden = {}, []
    for dim in ws.column_dimensions.values():
        lo, hi = dim.min or 1, dim.max or dim.min or 1
        for idx in range(lo, hi + 1):
            letter = get_column_letter(idx)
            if dim.width is not None and dim.customWidth:
                widths[letter] = round(float(dim.width), 2)
            if dim.hidden:
                hidden.append(letter)
    return dict(sorted(widths.items())), sorted(set(hidden), key=lambda s: (len(s), s))


def workbook_to_json(data: bytes) -> dict:
    try:
        wb = load_workbook(io.BytesIO(data))
    except Exception as exc:  # openpyxl raises several types for bad files
        raise ValidationError(f"Not a readable workbook: {exc}") from exc
    if "Meta" not in wb.sheetnames:
        raise ValidationError("Not a SARA workbook: no Meta sheet")

    refs: dict[str, str] = {}

    def ref_token(value):
        return refs.setdefault(value, f"@{len(refs) + 1}")

    meta = {}
    for row in wb["Meta"].iter_rows(min_col=1, max_col=2, values_only=True):
        if row[0] is not None:
            meta[str(row[0])] = row[1]
    sheets = []
    for ws in wb.worksheets:
        cells, unlocked = {}, []
        if ws.title != "Meta":  # the Meta values are reported once, below
            for row in ws.iter_rows():
                for cell in row:
                    v = cell.value
                    if v is not None:
                        if cell.column == 1 and cell.row >= 3 and isinstance(v, str) and REF_RE.match(v):
                            v = ref_token(v)
                        elif cell.column == 2 and cell.row >= 3 and isinstance(v, str) and CHECKSUM_RE.match(v):
                            v = "#"
                        elif hasattr(v, "isoformat"):
                            v = v.isoformat()
                        cells[cell.coordinate] = v
                    if not cell.protection.locked:
                        unlocked.append((cell.row, cell.column))
        widths, hidden_cols = _columns(ws)
        sheets.append({
            "title": ws.title,
            "state": ws.sheet_state,
            "cells": cells,
            "hidden_rows": sorted(i for i, d in ws.row_dimensions.items() if d.hidden),
            "hidden_columns": hidden_cols,
            "column_widths": widths,
            "freeze_panes": ws.freeze_panes,
            "auto_filter": ws.auto_filter.ref,
            "first_row_number_formats": {
                c.column_letter: c.number_format for c in ws[3] if c.number_format != "General"
            } if ws.max_row >= 3 else {},
            "protection": {k: getattr(ws.protection, k) for k in PROTECTION_FLAGS}
            | {"password": bool(ws.protection.password)},
            "unlocked": _ranges(unlocked),
            "data_validations": sorted(
                (
                    {
                        "range": str(dv.sqref),
                        "type": dv.type,
                        "operator": dv.operator,
                        "formula1": dv.formula1,
                        "formula2": dv.formula2,
                        "allow_blank": bool(dv.allow_blank),
                        "show_error": bool(dv.showErrorMessage),
                        "error_style": dv.errorStyle,
                    }
                    for dv in ws.data_validations.dataValidation
                ),
                key=lambda d: d["range"],
            ),
        })

    sec = wb.security
    out_meta = {k: v for k, v in meta.items() if k not in DROPPED_META}
    if "round_id" in out_meta:
        out_meta["round_id"] = "@round"
    return {
        "sheets": sheets,
        "defined_names": {name: dn.attr_text for name, dn in sorted(wb.defined_names.items())},
        "workbook_protection": {
            "lock_structure": bool(sec and sec.lockStructure),
            "lock_windows": bool(sec and sec.lockWindows),
            "lock_revision": bool(sec and sec.lockRevision),
        },
        "meta": out_meta,
    }
