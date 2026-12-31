"""Reading an uploaded register workbook (stage 4a4 brief 2, 9.3, 9.15).

Macros never run: the file is opened with openpyxl `read_only=True`, twice (`data_only=True` for the saved
values, `data_only=False` to see which cells hold a formula)."""
from __future__ import annotations

import datetime
import io
from dataclasses import dataclass, field
from decimal import Decimal

from django.core.exceptions import ValidationError
from openpyxl import load_workbook

MAX_ROWS = 5000
TOO_MANY_ROWS = "The sheet has more than 5000 rows; split it."
NOT_A_WORKBOOK = "Upload an .xlsx or .xlsm workbook."
ALLOWED_SUFFIXES = (".xlsx", ".xlsm")


@dataclass
class Row:
    number: int  # the row number in the sheet
    cells: dict  # heading -> text, or None when the cell is empty
    unsaved: set = field(default_factory=set)  # headings whose cell holds a formula with no saved value


@dataclass
class SheetData:
    headings: list
    rows: list  # every row from heading row + 1 to the last row with any value, blank ones included
    sheet_name: str = ""
    heading_row: int = 1


def _open(data: bytes, data_only: bool):
    try:
        return load_workbook(io.BytesIO(data), read_only=True, data_only=data_only, keep_vba=False)
    except Exception as exc:  # a bad zip, missing parts or broken XML are all "not a workbook"
        raise ValidationError(NOT_A_WORKBOOK) from exc


def check_name(file_name: str) -> None:
    if not (file_name or "").lower().endswith(ALLOWED_SUFFIXES):
        raise ValidationError(NOT_A_WORKBOOK)


def sheet_names(data: bytes) -> list[str]:
    wb = _open(data, True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def text(value) -> str | None:
    """A cell value as the text the import compares and stores (9.15): trimmed, no trailing `.0` on numbers,
    dates as YYYY-MM-DD, booleans as yes/no. None for an empty cell."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        return format(value, "f") if isinstance(value, Decimal) else str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, datetime.datetime):
        return value.date().isoformat() if value.time() == datetime.time(0) else value.isoformat(sep=" ")
    if isinstance(value, datetime.date):
        return value.isoformat()
    s = str(value).strip()
    return s or None


def _is_formula(value) -> bool:
    if isinstance(value, str):
        return value.startswith("=")
    return value is not None and type(value).__name__ in ("ArrayFormula", "DataTableFormula")


def _sheet(wb, name):
    if name not in wb.sheetnames:
        raise ValidationError(f"The file has no sheet '{name}'.")
    ws = wb[name]
    ws.reset_dimensions()
    return ws


def read(data: bytes, sheet: str, heading_row: int) -> SheetData:
    """Headings and rows of one sheet. Raises ValidationError for a bad file, sheet or heading row, a repeated
    heading, or more than 5000 data rows."""
    if heading_row < 1:
        raise ValidationError("The heading row must be 1 or more.")
    saved_wb, formula_wb = _open(data, True), _open(data, False)
    try:
        saved, formulas = _sheet(saved_wb, sheet), _sheet(formula_wb, sheet)
        saved_rows = saved.iter_rows(min_row=heading_row, values_only=True)
        formula_rows = formulas.iter_rows(min_row=heading_row, values_only=True)
        headings, columns, rows, last_filled = [], [], [], 0
        for index, (srow, frow) in enumerate(zip(saved_rows, formula_rows)):
            number = heading_row + index
            if index == 0:
                for col, value in enumerate(srow):
                    h = text(value)
                    if h:
                        if h in headings:
                            raise ValidationError(f"Heading '{h}' appears twice in row {number}.")
                        headings.append(h)
                        columns.append((col, h))
                continue
            cells, unsaved = {}, set()
            for col, h in columns:
                value = srow[col] if col < len(srow) else None
                cells[h] = text(value)
                if cells[h] is None and col < len(frow) and _is_formula(frow[col]):
                    unsaved.add(h)
            if any(v is not None for v in cells.values()) or unsaved:
                last_filled = len(rows) + 1
            rows.append(Row(number, cells, unsaved))
            if last_filled > MAX_ROWS:
                raise ValidationError(TOO_MANY_ROWS)
        if not headings:
            raise ValidationError(f"Row {heading_row} has no headings.")
        del rows[last_filled:]
        return SheetData(headings, rows, sheet, heading_row)
    finally:
        saved_wb.close()
        formula_wb.close()


def samples(sheet: SheetData, heading: str, count: int = 3) -> list[str]:
    """The first `count` different non-empty values of a column, for the map screen."""
    out = []
    for row in sheet.rows:
        value = row.cells.get(heading)
        if value is not None and value not in out:
            out.append(value)
            if len(out) == count:
                break
    return out
