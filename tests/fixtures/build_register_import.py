"""Builds the fictional register fixture for stage 4a4 (brief 8.1, 9.1, 9.2, 9.15, 9.19, 12.7).

    python tests/fixtures/build_register_import.py [output directory]

Writes register_import.xlsx and register_import.xlsm (default: this directory). One sheet `Site Register`
(title row, headings on row 3, an Excel table, dependent dropdowns with INDIRECT, formula columns whose cached
values are written into the sheet XML because openpyxl does not, one formula cell left without a cached value),
and a `Lists` sheet. The .xlsm is the same file with the macro-enabled content type (no macro part).
Output is deterministic. Everything in the files is made up.

Columns beyond the brief's list: `Asset Ref` (the substitute column of section 12.7) and `Size` (the rate
variant of section 9.2).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_customer_templates import _fixed_core, _rewrite, _save  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.workbook.defined_name import DefinedName  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation  # noqa: E402
from openpyxl.worksheet.table import Table, TableStyleInfo  # noqa: E402

HEADINGS = [
    "Building", "Floor", "Area/Wing", "Room", "SubSystem", "AssetType", "Description", "Manufacturer", "Model",
    "Barcode", "Serial No.", "Condition Rating", "Sub-System ID", "Asset Class ID", "Full Location", "Defects",
    "Login Details", "Asset Ref", "Size",
]
FIRST_ROW = 4
SUBSYSTEM_CODE = {"Intruder Detection": "SS-INT", "Access Control": "SS-ACC", "CCTV": "SS-CCT"}
# type -> (subsystem, class code); the codes are the demo client's, except the new class made in the test
TYPES = {
    "PIR Detector": ("Intruder Detection", "AC-PIRD"), "Alarm Panel": ("Intruder Detection", "AC-ALAR"),
    "Card Reader": ("Access Control", "AC-CARD"), "Door Controller": ("Access Control", "AC-DOOR"),
    "Fixed Camera": ("CCTV", "AC-FIXE"), "Recorder": ("CCTV", "AC-RECO"),
    "Demo Thermal Camera": ("CCTV", "AC-THER"),
}
NEW_CODE = "AC-THER"
MISSPELT = "Fixed Cammera"
UNKNOWN_MAKE = "Zentrix Security"
BAD_CONDITION = "6"
SHARED_BARCODE = "RACK-01"
CLASH_ASSET_REF = "BCA-017"  # equals another row's barcode: the duplicate barcode row error


def _row(building, floor, area, room, sub, kind, barcode="", cond=1, make="Demo Makers", asset_ref="", size="", n=[0]):
    n[0] += 1
    return {
        "Building": building, "Floor": floor, "Area/Wing": area, "Room": room, "SubSystem": sub, "AssetType": kind,
        "Description": f"{kind} {n[0]}", "Manufacturer": make, "Model": f"M-{n[0] % 7 + 1}", "Barcode": barcode,
        "Serial No.": f"SN{1000 + n[0]}", "Condition Rating": cond, "Defects": "", "Login Details": "admin / not-real",
        "Asset Ref": asset_ref, "Size": size,
    }


def rows() -> list[dict | None]:
    """The data rows in file order; None is a blank row."""
    out: list[dict | None] = []
    a, b = "Block A", "Block B"
    code = 0

    def bc():
        nonlocal code
        code += 1
        return f"BCA-{code:03d}"

    for room in ("Room 1", "Room 2", "Room 3", "Room 4"):  # 001-004
        out.append(_row(a, "Ground", "North Wing", room, "Intruder Detection", "PIR Detector", bc(), len(out) % 5 + 1))
    for room in ("Plant Room", "Plant Room", "Store"):  # 005-007, no area
        out.append(_row(a, "Ground", "", room, "Access Control", "Card Reader", bc(), 2))
    for room in ("Room 5", "Room 6", "Room 7", "Room 8"):  # 008-011
        out.append(_row(a, "Level 1", "East Wing", room, "CCTV", "Fixed Camera", bc(), 3))
    out.append(None)
    out.append(_row(a, "Level 1", "", "Comms", "Access Control", "Door Controller", bc(), 4, size="Small"))  # 012
    out.append(_row(a, "Level 1", "", "Comms", "Access Control", "Door Controller", bc(), 5, size="Large"))  # 013
    for room in ("Room 9", "Room 10", "Room 11", "Room 12"):  # 014-017
        out.append(_row(b, "Ground", "West Wing", room, "Intruder Detection", "PIR Detector", bc(), 1))
    for room in ("Room 13", "Room 14", "Room 15"):  # 018-020
        out.append(_row(b, "Ground", "West Wing", room, "Access Control", "Card Reader", bc(), 2))
    for room in ("Room 16", "Room 17", "Room 18"):  # 021-023
        out.append(_row(b, "Ground", "West Wing", room, "CCTV", "Fixed Camera", bc(), 3))
    for _ in range(3):  # 024-026, a class that does not exist until the test makes it
        out.append(_row(b, "Level 1", "", "Server", "CCTV", "Demo Thermal Camera", bc(), 2))
    out.append(_row(b, "Level 1", "", "Server", "CCTV", MISSPELT, bc(), 3))  # 027 misspelt class
    out.append(_row(b, "Level 1", "", "Server", "Intruder Detection", "PIR Detector", bc(), 3, make=UNKNOWN_MAKE))  # 028
    out.append(_row(b, "Level 1", "", "Office", "Access Control", "Card Reader", bc(), BAD_CONDITION))  # 029 condition
    out.append(None)
    # section 12.7: four rows sharing one barcode (not required, required, required, not required)
    # (every row has a barcode or an Asset Ref, so a second import into another site refuses every row)
    out.append(_row(a, "Level 1", "", "Rack", "Intruder Detection", "PIR Detector", SHARED_BARCODE, 2, asset_ref="REF-G1"))
    out.append(_row(a, "Level 1", "", "Rack", "Access Control", "Card Reader", SHARED_BARCODE, 2, asset_ref="REF-G2"))
    out.append(_row(a, "Level 1", "", "Rack", "CCTV", "Fixed Camera", SHARED_BARCODE, 2, asset_ref="REF-G3"))
    out.append(_row(a, "Level 1", "", "Rack", "Intruder Detection", "PIR Detector", SHARED_BARCODE, 2, asset_ref="REF-G4"))
    out.append(_row(a, "Level 1", "", "Rack", "Access Control", "Card Reader", "", 2, asset_ref="REF-N1"))  # no barcode
    out.append(_row(a, "Level 1", "", "Rack", "CCTV", "Fixed Camera", "", 2, asset_ref=CLASH_ASSET_REF))  # clash
    return out


def _lookup_cells(row: dict) -> dict[str, str]:
    sub = row["SubSystem"]
    kind = row["AssetType"]
    return {
        "Sub-System ID": SUBSYSTEM_CODE.get(sub, ""),
        "Asset Class ID": TYPES[kind][1] if kind in TYPES else "",
    }


def _full_location(row: dict) -> str:
    return "-".join(str(row[k]) for k in ("Building", "Floor", "Area/Wing", "Room") if row[k])


def build_workbook(cached: dict[str, str]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Site Register"
    lists = wb.create_sheet("Lists")
    ws["A1"] = "Fictional site register (made up)"
    col = {h: i + 1 for i, h in enumerate(HEADINGS)}
    letter = {h: ws.cell(row=1, column=i).column_letter for h, i in col.items()}
    for h, i in col.items():
        ws.cell(row=3, column=i, value=h)
    # Lists: subsystem codes A:B, type lists D:F (named for INDIRECT), type codes H:I
    lists["A1"], lists["B1"] = "SubSystem", "Code"
    for i, (sub, code) in enumerate(SUBSYSTEM_CODE.items(), start=2):
        lists.cell(row=i, column=1, value=sub)
        lists.cell(row=i, column=2, value=code)
    for c, sub in enumerate(SUBSYSTEM_CODE, start=4):
        lists.cell(row=1, column=c, value=sub)
        kinds = [k for k, (s, _) in TYPES.items() if s == sub]
        for r, kind in enumerate(kinds, start=2):
            lists.cell(row=r, column=c, value=kind)
        ref = f"Lists!${lists.cell(row=1, column=c).column_letter}$2:${lists.cell(row=1, column=c).column_letter}${len(kinds) + 1}"
        wb.defined_names[sub.replace(" ", "_")] = DefinedName(sub.replace(" ", "_"), attr_text=ref)
    lists["H1"], lists["I1"] = "AssetType", "Code"
    for i, (kind, (_, code)) in enumerate(TYPES.items(), start=2):
        lists.cell(row=i, column=8, value=kind)
        lists.cell(row=i, column=9, value=code)
    last_type = len(TYPES) + 1

    data = rows()
    for offset, row in enumerate(data):
        r = FIRST_ROW + offset
        if row is None:
            continue  # a blank row, formulas and all
        for h, i in col.items():
            if h in ("Sub-System ID", "Full Location", "Asset Class ID"):
                continue
            ws.cell(row=r, column=i, value=row[h] if row[h] != "" else None)
        ws.cell(row=r, column=col["Sub-System ID"],
                value=f'=IFERROR(VLOOKUP({letter["SubSystem"]}{r},Lists!$A$2:$B$4,2,FALSE),"")')
        ws.cell(row=r, column=col["Asset Class ID"],
                value=f'=IFERROR(VLOOKUP({letter["AssetType"]}{r},Lists!$H$2:$I${last_type},2,FALSE),"")')
        ws.cell(row=r, column=col["Full Location"],
                value=f'=_xlfn.TEXTJOIN("-",TRUE,{letter["Building"]}{r}:{letter["Room"]}{r})')
        for h, value in {**_lookup_cells(row), "Full Location": _full_location(row)}.items():
            cached[f"{letter[h]}{r}"] = value
    # the one formula cell without a saved value (brief 9.3): the last row's Full Location
    cached.pop(f'{letter["Full Location"]}{FIRST_ROW + len(data) - 1}', None)

    end = FIRST_ROW + len(data) - 1
    table = Table(displayName="SiteRegister", ref=f"A3:{letter['Size']}{end}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(table)
    dv = DataValidation(type="list", formula1=f'INDIRECT(SUBSTITUTE({letter["SubSystem"]}{FIRST_ROW}," ","_"))',
                        allow_blank=True)
    dv.add(f'{letter["AssetType"]}{FIRST_ROW}:{letter["AssetType"]}{end}')
    ws.add_data_validation(dv)
    return wb


def _with_cached(cached: dict[str, str]):
    def edit(xml: str) -> str:
        for ref, value in cached.items():
            pattern = rf'<c r="{ref}"([^>]*)><f>(.*?)</f>(?:<v\s*/>|<v></v>)?</c>'
            m = re.search(pattern, xml)
            assert m, f"{ref} formula not found"
            safe = value.replace("&", "&amp;").replace("<", "&lt;")
            xml = xml.replace(m.group(0), f'<c r="{ref}"{m.group(1)} t="str"><f>{m.group(2)}</f><v>{safe}</v></c>')
        return xml
    return edit


def build_xlsx() -> bytes:
    cached: dict[str, str] = {}
    data = _save(build_workbook(cached))
    return _rewrite(data, {"xl/worksheets/sheet1.xml": _with_cached(cached), "docProps/core.xml": _fixed_core})


def build_xlsm() -> bytes:
    plain = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
    macro = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
    return _rewrite(build_xlsx(), {"[Content_Types].xml": lambda xml: xml.replace(plain, macro)})


FILES = {"register_import.xlsx": build_xlsx, "register_import.xlsm": build_xlsm}


def main(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name, build in FILES.items():
        (target / name).write_bytes(build())
        print("wrote", target / name)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent)
