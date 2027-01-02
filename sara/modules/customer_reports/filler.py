"""Template + data -> typed cell values -> package fill (stage 4a3 brief 2.7, 3.8, 10.17, 10.18)."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from . import combine, package, rows, sources
from .models import CustomerTemplate, read_file

EPOCH = date(1899, 12, 30)
CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f]")
MAX_CHARS = 32767
# the service summary's counts are always written as numbers, whatever type the column was saved with (4a5-1 7.14)
NUMERIC_SOURCES = {"service_summary": {"serviced", "passed", "failed", "not_tested"}}


def serial(d: date) -> int:
    return (d - EPOCH).days


def _clip(value: str, n: int = 60) -> str:
    return value if len(value) <= n else value[:n] + "..."


def parse_date(text: str):
    try:
        return date.fromisoformat(text.strip()[:10])
    except ValueError:
        return None


def parse_number(text: str):
    try:
        d = Decimal(text.strip())
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def normalised_map(value_map) -> dict[str, str]:
    return {str(k).strip(): str(v) for k, v in (value_map or {}).items()}


def typed(value, output_type: str, value_map: dict | None = None):
    """(cell value, issue text or ''): None as the value leaves the cell empty."""
    text = rows.text_of(value)
    mapped = normalised_map(value_map).get(text.strip(), text) if value_map else text
    if mapped.strip() == "":
        return None, ""
    if output_type == "number":
        d = parse_number(mapped)
        if d is None:
            return None, "not a number"
        return ("num", format(d, "f")), ""
    if output_type == "date":
        d = value if isinstance(value, date) and mapped == text else parse_date(mapped)
        if d is None:
            return None, "not a date"
        return ("num", str(serial(d))), ""
    issue = ""
    if CONTROL_RE.search(mapped):
        mapped = CONTROL_RE.sub("", mapped)
        issue = "control characters removed"
    if len(mapped) > MAX_CHARS:
        return None, f"longer than {MAX_CHARS} characters"
    return (("text", mapped) if mapped else None), issue


def column_value(col, row: dict):
    """The column's source value for a row: a list-valued source comes back joined by the column's own rules
    (4a7 brief 1.3); a location path uses the column's Join with as its level separator when it has one. A combined
    column is its parts joined by the column's Join with (brief 2)."""
    if col.parts is not None:
        return combine.combined(col.parts, row, col.join_with, col.skip_blanks)
    if col.source_key == "location_path":
        level_sep = col.path_level_separator if col.join_with is None else col.join_with
        return rows.location_path(row, col.path_include_site, col.path_site_separator, level_sep,
                                  (col.path_separator_2, col.path_separator_3, col.path_separator_4))
    return combine.render(row.get(col.source_key, ""), col.join_with, col.skip_blanks, col.remove_repeats)


def fill_template(template: CustomerTemplate, data: rows.Data) -> tuple[bytes, dict]:
    columns: dict[str, list] = {}
    issues: list[dict] = []
    first = template.first_data_row
    for col in template.columns.all():
        if not col.source_key and not col.fixed_text and col.parts is None:
            continue  # SARA writes nothing
        out = []
        for i, row in enumerate(data.rows):
            if col.fixed_text:
                value, issue = typed(col.fixed_text, col.output_type)
            else:
                kind_type = "number" if col.source_key in NUMERIC_SOURCES.get(template.kind, ()) else col.output_type
                raw = column_value(col, row)
                value, issue = typed(raw, kind_type, col.value_map)
            if issue:
                shown = rows.text_of(raw) if col.source_key or col.parts is not None else col.fixed_text
                issues.append({"row": first + i, "column": col.letter, "value": _clip(shown), "reason": issue})
            out.append(value)
        columns[col.letter] = out
    header = {}
    for cell in template.header_cells.all():
        if not cell.source_key and not cell.fixed_text and cell.parts is None:
            continue
        if cell.parts is not None:
            raw = combine.combined(cell.parts, data.header, cell.join_with, cell.skip_blanks)
        else:
            raw = cell.fixed_text if cell.fixed_text else combine.render(
                data.header.get(cell.source_key, ""), cell.join_with, cell.skip_blanks, cell.remove_repeats)
        value, issue = typed(raw, cell.output_type)
        if issue:
            issues.append({"cell": cell.cell, "value": _clip(rows.text_of(raw)), "reason": issue})
        header[cell.cell] = value
    blob, report = package.fill_package(read_file(template.file), template.sheet_name, first, header, columns)
    report["issues"] = issues
    report["notes"] = list(data.notes)
    return blob, report
