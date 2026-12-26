"""Reading a returned round workbook (stage 3b-2 brief 4.1 and 4.2, clarifications 3 and 4).

Pure reading: no database writes. The generator's checksum helpers come through rounds.api.
"""
from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from openpyxl import load_workbook

import sara.modules.rounds.api as rounds_api

NOT_SARA = "This is not a SARA round workbook."
SKIP_SHEETS = {"Tasks", "Help", "Lists", "Meta"}
FIRST_ROW = 3
BAD_TITLE_CHARS = "[]:*?/\\"


def sheet_title(subsystem_name: str) -> str:
    """The sheet title the generator gives a subsystem (kept in step with rounds.workbook)."""
    return "".join("-" if c in BAD_TITLE_CHARS else c for c in subsystem_name)[:31]


@dataclass
class SheetRow:
    number: int
    ref: str
    checksum: str
    cells: dict  # key -> raw cell text (cell_text, not stripped)


@dataclass
class Sheet:
    title: str
    keys: list  # row 1 keys from column C on, in column order
    rows: list = field(default_factory=list)


def load(data: bytes):
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
    except Exception:  # noqa: BLE001 - anything unreadable is "not a SARA workbook"
        raise ValidationError(NOT_SARA) from None
    return wb


def read_meta(wb) -> dict:
    if "Meta" not in wb.sheetnames:
        raise ValidationError(NOT_SARA)
    ws = wb["Meta"]
    meta = {}
    for r in range(1, ws.max_row + 1):
        k = ws.cell(r, 1).value
        if k not in (None, ""):
            meta[str(k).strip()] = rounds_api.cell_text(ws.cell(r, 2).value).strip()
    if not meta.get("sara_format"):  # missing or blank: not a SARA workbook (4.1.1)
        raise ValidationError(NOT_SARA)
    return meta


def as_int(text):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return None


def read_sheets(wb) -> list[Sheet]:
    sheets = []
    for ws in wb.worksheets:
        if ws.title in SKIP_SHEETS or rounds_api.cell_text(ws.cell(1, 1).value).strip() != "asset_ref":
            continue
        cols = {}
        for c in range(3, ws.max_column + 1):
            key = rounds_api.cell_text(ws.cell(1, c).value).strip()
            if key:
                cols[c] = key
        sheet = Sheet(ws.title, list(cols.values()))
        for r in range(FIRST_ROW, ws.max_row + 1):
            sheet.rows.append(SheetRow(
                r,
                rounds_api.cell_text(ws.cell(r, 1).value).strip(),
                rounds_api.cell_text(ws.cell(r, 2).value).strip(),
                {key: rounds_api.cell_text(ws.cell(r, c).value) for c, key in cols.items()},
            ))
        sheets.append(sheet)
    return sheets


def meta_checksum(meta: dict, sheets: list[Sheet]) -> str:
    """The generator's Meta checksum, recomputed from what the file now says (clarification 4)."""
    payload = {
        "round_id": as_int(meta.get("round_id")),
        "copy_number": as_int(meta.get("copy_number")),
        "workbook_version": as_int(meta.get("workbook_version")),
        "template_version": as_int(meta.get("template_version")),
        "sheets": {s.title: [[r.ref, r.checksum] for r in s.rows if r.ref] for s in sheets},
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def prefilled_pairs(sheet: Sheet, row: SheetRow) -> list[tuple[str, str]]:
    """The (key, text) pairs the row checksum covers: row-1 keys minus the entry keys, column order."""
    return [(k, row.cells.get(k, "")) for k in sheet.keys if k not in rounds_api.ENTRY_KEYS]


def row_is_blank(sheet: Sheet, row: SheetRow) -> bool:
    return not row.ref and not any(v.strip() for k, v in row.cells.items() if k != "subsystem")


def checksum_holds(sheet: Sheet, row: SheetRow) -> bool:
    return rounds_api.row_checksum(row.ref, prefilled_pairs(sheet, row)) == row.checksum


def check_workbook(copy_id: int, info: dict, data: bytes):
    """Section 4.1 checks 1 to 6 in order. Returns (wb, meta, sheets); refuses with ValidationError."""
    wb = load(data)
    meta = read_meta(wb)
    if meta["sara_format"] != "3":
        raise ValidationError(
            f"This workbook is format {meta['sara_format']}; SARA imports format 3 only. Generate a new copy.")
    from sara.core.models import Round

    if as_int(meta.get("round_id")) != info["round_id"] or as_int(meta.get("copy_number")) != info["copy_number"]:
        if not Round.objects.filter(pk=as_int(meta.get("round_id")) or 0).exists():
            raise ValidationError("This workbook's round is not in SARA.")
        raise ValidationError(
            f"This workbook is copy {meta.get('copy_number')} of round {info['site_code']} {info['period_label']}, "
            "not the copy you chose.")
    if info["status"] == "void":
        raise ValidationError("This copy is void.")
    if info["status"] == "imported":
        raise ValidationError("This copy is already imported.")
    if as_int(meta.get("workbook_version")) != info["version"]:
        raise ValidationError(
            f"This is version {meta.get('workbook_version')}; the current version of this copy is "
            f"{info['version']}. Ask the technician to fill in the current version.")
    sheets = read_sheets(wb)
    if meta.get("checksum") != info["checksum"] or meta_checksum(meta, sheets) != info["checksum"]:
        raise ValidationError("The workbook's Meta sheet has been changed; it cannot be imported.")
    return wb, meta, sheets
