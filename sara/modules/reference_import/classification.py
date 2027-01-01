"""Classification sheet import (stage 4a5-2 brief 1): a client's code sheet sets the detail flags of its class codes.

Matching is by code only (trimmed, case-blind). Names in the file are shown for reading, never matched."""
from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction

from sara.core.models import ClientClassCode

# target key, label, ClientClassCode flag field (None: not a flag), the short word shown in a change line
TARGETS = [
    ("code", "Code (required)", None, ""),
    ("subsystem", "Subsystem", None, ""),
    ("asset_type", "Asset type", None, ""),
    ("barcode", "Barcode Y/N", "barcode_required", "barcode"),
    ("group", "Group Y/N", "is_group", "group"),
    ("make", "Make Y/N", "make_required", "make"),
    ("model", "Model Y/N", "model_required", "model"),
    ("serial", "Serial Y/N", "serial_required", "serial"),
]
FLAG_TARGETS = [t for t in TARGETS if t[2]]
# heading text (lower case, trimmed) each target is pre-picked from
GUESS = {
    "code": ("asset class structure id", "class code", "code", "client code", "id"),
    "subsystem": ("sub-system", "subsystem", "sub system"),
    "asset_type": ("asset type", "type"),
    "barcode": ("barcode (y/n)", "barcode"),
    "group": ("group (y/n)", "group"),
    "make": ("make", "make (y/n)"),
    "model": ("model", "model (y/n)"),
    "serial": ("serial no.", "serial no", "serial", "serial number", "serial (y/n)"),
}
NEEDS_CODE = "Map one column to Code."


def guess_columns(headings) -> dict:
    """target -> heading for each target a heading's text names (case-blind, trimmed); others are ''."""
    by_text = {}
    for h in headings:
        by_text.setdefault(h.strip().lower(), h)
    return {key: next((by_text[g] for g in names if g in by_text), "") for key, names in GUESS.items()}


def yes_no(value) -> bool:
    """`Y`, `Yes`, `True` are true; `N`, `No`, blank and anything else are false (case-blind)."""
    return (value or "").strip().lower() in ("y", "yes", "true")


def norm(code) -> str:
    return (code or "").strip().lower()


@dataclass
class FileRow:
    number: int
    code: str
    subsystem: str
    asset_type: str
    flags: dict  # ClientClassCode field -> bool, for the mapped flag columns only


@dataclass
class Match:
    row: FileRow
    record: ClientClassCode
    changes: list  # (word, old, new)

    @property
    def sara_name(self) -> str:
        r = self.record
        if r.asset_class_id:
            return f"{r.asset_class.group.name} / {r.asset_class.name}"
        return r.class_group.name

    @property
    def change_text(self) -> str:
        return "; ".join(f"{w} {'Y' if old else 'N'} -> {'Y' if new else 'N'}" for w, old, new in self.changes)


@dataclass
class Preview:
    matched: list = field(default_factory=list)  # [Match] in file order
    not_in_file: list = field(default_factory=list)  # [ClientClassCode]
    not_in_sara: list = field(default_factory=list)  # [FileRow]
    duplicates: list = field(default_factory=list)  # [FileRow] repeated code, later rows ignored
    blank_codes: int = 0

    @property
    def changing(self):
        return [m for m in self.matched if m.changes]


def file_rows(sheet, columns: dict) -> tuple[list, list, int]:
    """(rows, duplicates, rows with no code). `columns` is target -> heading ('' = not mapped). The first row of a
    repeated code counts; a row with no code is skipped."""
    rows, dupes, blanks, seen = [], [], 0, set()
    for r in sheet.rows:
        def cell(key):
            return (r.cells.get(columns.get(key, "")) or "").strip() if columns.get(key) else ""

        code = cell("code")
        if not any(v for v in r.cells.values()):
            continue
        if not code:
            blanks += 1
            continue
        flags = {field_name: yes_no(cell(key)) for key, _l, field_name, _w in FLAG_TARGETS if columns.get(key)}
        row = FileRow(r.number, code, cell("subsystem"), cell("asset_type"), flags)
        if norm(code) in seen:
            dupes.append(row)
            continue
        seen.add(norm(code))
        rows.append(row)
    return rows, dupes, blanks


def _records(client_id):
    out: dict[str, list] = {}
    qs = ClientClassCode.objects.filter(client_id=client_id).select_related(
        "class_group", "asset_class__group").order_by("code", "pk")
    for rec in qs:
        out.setdefault(norm(rec.code), []).append(rec)
    return out


def build_preview(client_id, sheet, columns: dict) -> Preview:
    rows, dupes, blanks = file_rows(sheet, columns)
    by_code = _records(client_id)
    words = {f: w for _k, _l, f, w in FLAG_TARGETS}
    p = Preview(duplicates=dupes, blank_codes=blanks)
    in_file = set()
    for row in rows:
        records = by_code.get(norm(row.code))
        if not records:
            p.not_in_sara.append(row)
            continue
        in_file.add(norm(row.code))
        for rec in records:
            changes = [(words[f], getattr(rec, f), new) for f, new in row.flags.items() if getattr(rec, f) != new]
            p.matched.append(Match(row, rec, changes))
    p.not_in_file = [rec for code, recs in by_code.items() if code not in in_file for rec in recs]
    return p


def apply(preview: Preview) -> dict:
    """Write the changes of the matched rows in one transaction, one audit entry per changed row."""
    changed = 0
    with transaction.atomic():
        for m in preview.changing:
            for field_name, new in m.row.flags.items():
                setattr(m.record, field_name, new)
            m.record.save()
            changed += 1
    return {"changed": changed, "unchanged": len(preview.matched) - changed,
            "not_in_file": len(preview.not_in_file), "not_in_sara": len(preview.not_in_sara)}
