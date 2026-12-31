"""Builds the fictional files of scenario step 12 (stage 4a5-1 brief 6.2).

    python tests/fixtures/build_completed_workbook.py [output directory]

Writes three workbooks (default: this directory), all made up:

  site_register_s6.xlsx    sheet `Register`, headings on row 1, 30 assets DS1..DS30 of site DEMO-S6.
  numbers_s6.xlsx          sheet `WO numbers`: one number per subsystem and frequency, one `NA` line, one line for
                           a subsystem the contract has no rule for (`Fire Detection`).
  completed_s6.xlsx        sheet `Done`, title row 1 and headings on row 2, the contractor's own headings: results
                           `Y`/`N`, joined initials `AB/CD`, DS3 with a changed model, a new asset DS31, DS29 and
                           DS30 with a blank result.

Output is deterministic apart from what openpyxl stamps into the file properties.
"""
from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import Workbook

SUBSYSTEMS = [("Intruder Detection", "Demo PIR Detector"), ("Access Control", "Demo Card Reader"),
              ("CCTV", "Demo Fixed Camera")]
REGISTER_HEADINGS = ["Building", "Floor", "Area", "Room", "System", "Device Type", "Make", "Model", "Barcode",
                     "Site Ref"]
NUMBERS_HEADINGS = ["System", "Interval", "Customer WO", "Contractor WO"]
COMPLETED_HEADINGS = ["Ref No", "Building", "Floor", "Area", "Room", "System", "Device Type", "Model No", "Outcome", "Done By", "Comments", "Priority", "Follow-up"]
FAILED = ("DS4", "DS8", "DS12", "DS16", "DS20")
BLANK = ("DS29", "DS30")
JOINED = tuple(f"DS{n}" for n in range(1, 11))
CHANGED_MODEL = "DS3"


def register_rows() -> list[list[str]]:
    rows = []
    for n in range(1, 31):
        system, cls = SUBSYSTEMS[(n - 1) % 3]
        rows.append(["Block A", "Ground", f"Wing {1 + n % 2}", f"Room {n}", system, cls, "Zentrix Security", "M-100",
                     f"S6-{n:03d}", f"DS{n}"])
    return rows


def completed_rows(severity: str = "Safety") -> list[list[str]]:
    rows = []
    for r in register_rows():
        ref = r[-1]
        result = "" if ref in BLANK else ("N" if ref in FAILED else "Y")
        who = "" if not result else ("AB/CD" if ref in JOINED else "AB")
        model = "M-200" if ref == CHANGED_MODEL else r[7]
        rows.append([ref, r[0], r[1], r[2], r[3], r[4], r[5], model, result, who, "see note" if result == "N" else "", severity if result == "N" else "", "Yes" if result == "N" else ""])
    rows.append(["DS31", "Block A", "Ground", "Wing 1", "Room 31", "Intruder Detection", "Demo PIR Detector", "M-100", "Y", "CD", "", "", ""])
    return rows


def _save(headings, rows, sheet, path: Path, title_row: bool = False) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    if title_row:
        ws.append(["Completed maintenance round (fictional)"])
    ws.append(headings)
    for row in rows:
        ws.append(row)
    wb.save(path)


def build(out: Path, severity: str = "Safety") -> None:
    _save(REGISTER_HEADINGS, register_rows(), "Register", out / "site_register_s6.xlsx")
    numbers = [["Intruder Detection", "6 Monthly", "C6-INT", "K6-INT"], ["Access Control", "6M", "NA", "NA"],
               ["CCTV", "6M", "C6-CCT", "K6-CCT"], ["Fire Detection", "6M", "C6-FIR", "K6-FIR"]]
    _save(NUMBERS_HEADINGS, numbers, "WO numbers", out / "numbers_s6.xlsx")
    _save(COMPLETED_HEADINGS, completed_rows(severity), "Done", out / "completed_s6.xlsx", title_row=True)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    build(target)
    print(f"wrote 3 workbooks to {target}")
