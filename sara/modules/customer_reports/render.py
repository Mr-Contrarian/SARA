"""Report layouts on screen, in Excel and in PDF (stage 4a8 A5): rows of source values -> one section.

A layout is a customer template with no workbook. Its columns are the same columns the customer-template fill uses
(`filler.column_value`), so a joined list, a combined column and a location path read the same in both. Sort, group
by and the totals row come from the layout; the code fixes no column.

Row dicts are the source dicts of `rows.py` (plus, for the assurance report, the reports module's own rows). A row
with `_bold` is shown bold (subsystem lines of the assurance report).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from . import filler, rows

# Count columns a service summary or assurance layout adds up in its group heading and total rows.
SUMMABLE = {"serviced", "passed", "failed", "not_tested", "due", "not_tested_no_access", "not_tested_other",
            "not_reported"}
TOTAL_KINDS = {"service_summary"}
TOTAL_LABEL = "Total"


def _coerce(value, col):
    """The cell value: a value map applied, then the column's output type (text, number, date)."""
    if col.value_map:
        mapped = filler.normalised_map(col.value_map).get(rows.text_of(value).strip().lower())
        if mapped is not None:
            return _typed(mapped, col)
    return _typed(_status_label(col, value), col)


def _status_label(col, value):
    """Status sources hold the stored value ('active'); reports on screen show its label ('Active'). Value maps and
    customer-template fills still see the stored value, so a map written as 'active = In service' keeps working."""
    from sara.core.models import Asset, Defect

    choices = {"status": Asset.Status, "defect_status": Defect.Status}.get(col.source_key)
    if choices is not None and isinstance(value, str) and value in choices.values:
        return choices(value).label
    return value


def _typed(value, col):
    kind = col.output_type
    if kind == "number":
        if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
            return value
        text = rows.text_of(value).strip()
        if not text:
            return ""
        number = filler.parse_number(text)
        if number is None:
            return text
        return int(number) if number == number.to_integral_value() and "." not in text else number
    if kind == "date":
        if isinstance(value, date):
            return value
        text = rows.text_of(value).strip()
        return filler.parse_date(text) or text if text else ""
    if value is None:
        return ""
    return value if isinstance(value, (str, int, Decimal, date)) and not isinstance(value, bool) else rows.text_of(value)


def cell_of(col, row: dict):
    if col.fixed_text and not col.source_key and col.parts is None:
        return _coerce(col.fixed_text, col)
    return _coerce(filler.column_value(col, row), col)


def _sort_value(source: str, row: dict):
    """A comparable key for one source value: numbers and dates by value, text without case."""
    if source == "location_path":
        site, levels = row.get("_loc", ("", ()))
        return (1, "", tuple(str(x).lower() for x in levels))
    value = row.get(source, "")
    if isinstance(value, (list, tuple)):
        value = "; ".join(rows.text_of(v) for v in value)
    if isinstance(value, bool) or value is None or value == "":
        return (0, "", ())
    if isinstance(value, (int, Decimal)):
        return (1, Decimal(value), ())
    if isinstance(value, date):
        return (1, Decimal(value.toordinal()), ())
    text = rows.text_of(value)
    try:
        return (1, Decimal(text), ())
    except InvalidOperation:
        return (2, text.lower(), ())


def _key(source: str, row: dict):
    kind, num, tail = _sort_value(source, row)
    if isinstance(num, Decimal):
        return (kind, num, "", tail)
    return (kind, Decimal(0), num, tail)


def sort_rows(data_rows: list[dict], sort: list, group_by: str = "") -> list[dict]:
    """Stable multi-key sort, the last key first. The group column sorts before the layout's own sort keys."""
    keys = ([{"source": group_by}] if group_by else []) + [s for s in sort or [] if isinstance(s, dict) and s.get("source")]
    out = list(data_rows)
    for item in reversed(keys):
        out.sort(key=lambda r, s=item["source"]: _key(s, r), reverse=bool(item.get("desc")))
    return out


def _group_text(value) -> str:
    return rows.text_of(value) or "(blank)"


def build_section(layout, columns: list[dict], data_rows: list[dict]) -> dict:
    """{heading, columns, rows, bold, keys} for `columns` (api.layout_columns) over `data_rows`.

    Rows are sorted by the layout's sort. With a group by, a heading row (the group's value and its row count; the
    sum of each count column for a service summary layout) comes before each group's rows. A service summary layout
    ends with a Total row."""
    headings = [c["heading"] for c in columns]
    keys = [c["key"] for c in columns]
    group_by = layout.group_by or ""
    ordered = sort_rows(data_rows, layout.sort, group_by)
    out: list[list] = []
    bold: set[int] = set()
    sums = {i: Decimal(0) for i, c in enumerate(columns) if c["key"] in SUMMABLE}
    with_totals = layout.kind in TOTAL_KINDS

    def add_sums(into: dict, row: dict) -> None:
        for i in into:
            v = row.get(keys[i])
            if isinstance(v, (int, Decimal)) and not isinstance(v, bool):
                into[i] += v

    def heading_row(label: str, count: int, group_sums: dict) -> list:
        cells: list[object] = [""] * len(columns)
        if cells:
            cells[0] = f"{label} ({count})"
        for i, total in group_sums.items():
            if i:
                cells[i] = int(total)
        return cells

    grand = dict.fromkeys(sums, Decimal(0))
    groups: list[tuple[str, list[dict]]] = []
    if group_by:
        for row in ordered:
            label = _group_text(row.get(group_by, ""))
            if not groups or groups[-1][0] != label:
                groups.append((label, []))
            groups[-1][1].append(row)
    else:
        groups = [("", ordered)]
    for label, members in groups:
        if group_by:
            part = dict.fromkeys(sums, Decimal(0))
            for row in members:
                add_sums(part, row)
            bold.add(len(out))
            out.append(heading_row(label, len(members), part))
        for row in members:
            if row.get("_bold"):
                bold.add(len(out))
            out.append([cell_of(c["column"], row) for c in columns])
    for row in ordered:
        add_sums(grand, row)
    if with_totals and ordered and sums:
        total: list[object] = [""] * len(columns)
        if total:
            total[0] = TOTAL_LABEL
        for i, v in grand.items():
            if i:
                total[i] = int(v)
        bold.add(len(out))
        out.append(total)
    return {"heading": "", "columns": headings, "rows": out, "bold": bold, "keys": keys}
