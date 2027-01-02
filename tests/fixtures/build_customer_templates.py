"""Builds the two fictional customer template fixtures (stage 4a3 brief 6, clarification 10.14).

    python tests/fixtures/build_customer_templates.py [output directory]

Writes customer_handover_template.xlsx and customer_defects_template.xlsx (default: this directory). The
workbooks are written with openpyxl, then the sheet XML is edited so it looks like Excel's own output:
mc:Ignorable with the x14ac/xr/xr2/xr3 namespaces, x14ac:dyDescent on rows, xr:uid on the worksheet, one shared
formula in the defects table, and the x14 extension list (cross-sheet dropdown) as the last child of <worksheet>.
The output is deterministic (fixed properties and zip timestamps). Everything in the files is made up.
"""
from __future__ import annotations

import datetime
import io
import re
import sys
import zipfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Border, Font, PatternFill, Side
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableColumn, TableFormula, TableStyleInfo

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
EXTRA_NS = (
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'mc:Ignorable="x14ac xr xr2 xr3" '
    'xmlns:x14ac="http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac" '
    'xmlns:xr="http://schemas.microsoft.com/office/spreadsheetml/2014/revision" '
    'xmlns:xr2="http://schemas.microsoft.com/office/spreadsheetml/2015/revision2" '
    'xmlns:xr3="http://schemas.microsoft.com/office/spreadsheetml/2016/revision3"'
)
FIXED_TIME = datetime.datetime(2026, 1, 1, 0, 0, 0)
ZIP_TIME = (2026, 1, 1, 0, 0, 0)
THIN = Side(style="thin", color="999999")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

HANDOVER_HEADINGS = [
    "Asset Ref", "Barcode", "Updated Barcode", "Asset Class", "Description", "Updated Description", "Location",
    "Level 1", "Level 2", "Level 3", "Condition", "Updated Condition", "Manufacturer", "Updated Manufacturer",
    "Model", "Serial Number", "Date Installed", "Status", "Serviced", "Defect Raised", "Technicians", "Vendor",
    "Customer Tag", "Cost Centre", "Owner", "Warranty Expiry", "Check", "Customer Notes", "Budget Code",
    "Reviewed By", "Review Date", "Approved", "Priority", "Region", "Contact", "Remarks",
]
STATUS_LIST = ["In service", "Out of service", "Faulty", "Disposed"]
DEFECT_HEADINGS = [
    "Defect No", "Barcode", "Description", "Manufacturer", "Model", "Location", "Severity", "Labour Required",
    "Labour Hours", "Labour Rate", "Material Net", "Labour Cost", "Material Cost", "Total", "Comments", "Due Date",
]
QUOTE_HEADINGS = [
    "Client Asset ID", "Site Asset Ref", "Barcode", "Description", "Make", "Model", "Location", "Fault",
    "Rectification", "Severity", "Category", "SOR Code", "SOR Description", "SOR Rate Applied", "Labour Hours",
    "Labour Rate per Hour", "Material Qty", "Material Unit Cost", "Equipment Hire", "Comments",
    "When Can Work Be Completed", "Total Labour", "Total Material", "Total Cost",
]


def _uid(n: int) -> str:
    return "{00000000-0001-0000-%04d-000000000000}" % n


# ---- the two workbooks (openpyxl part) ----

def _handover() -> Workbook:
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "Version"
    ws0["A1"] = "Customer asset capture template"
    ws0["A2"] = "Version 3.2 (fictional)"
    ws1 = wb.create_sheet("Instructions")
    ws1["A1"] = "Fill one row per asset. Do not change the headings or the Lists sheet."
    ws = wb.create_sheet("Asset Data")
    lists = wb.create_sheet("Lists")
    for i, status in enumerate(STATUS_LIST, start=1):
        lists.cell(row=i, column=1, value=status)
    for i in range(1, 6):
        lists.cell(row=i, column=2, value=i)
    lists.sheet_state = "hidden"
    ws["A2"] = "Asset handover sheet"
    ws["A2"].font = Font(bold=True, size=14)
    for row, label in ((4, "Job title"), (5, "Contractor"), (6, "Visit date")):
        ws.cell(row=row, column=1, value=label).font = Font(bold=True)
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=4)
    ws["B6"].number_format = "yyyy/mm/dd"
    ws["A8"] = "Summary"
    ws["B8"] = '=B5&" - "&B4&" - "&B6'
    ws["AE9"] = "Customer use only"
    ws["AE9"].fill = PatternFill("solid", fgColor="DDDDDD")
    for col, head in enumerate(HANDOVER_HEADINGS, start=1):
        cell = ws.cell(row=10, column=col, value=head)
        cell.font = Font(bold=True)
        cell.border = BOX
        cell.fill = PatternFill("solid", fgColor="BBD7EE")
        ws.cell(row=11, column=col).border = BOX
    ws["Q11"].number_format = "yyyy/mm/dd"
    ws["AA11"] = '=IF(A11="","",LEN(A11))'
    ws["Z11"].number_format = "yyyy/mm/dd"
    wb.defined_names["AssetStatuses"] = DefinedName("AssetStatuses", attr_text="Lists!$A$1:$A$4")
    wb.active = 2
    return wb


def _defects() -> Workbook:
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "Instructions"
    ws0["A1"] = "List each defect in the table on the Defects sheet."
    ws = wb.create_sheet("Defects")
    lst = wb.create_sheet("List")
    for i, sev in enumerate(["Critical", "Major", "Minor", "Cosmetic"], start=1):
        lst.cell(row=i, column=1, value=sev)
    lst.sheet_state = "hidden"
    for row, label in ((4, "Job number"), (5, "Date"), (6, "Agreement"), (7, "Location")):
        ws.cell(row=row, column=1, value=label).font = Font(bold=True)
    ws["B5"].number_format = "yyyy/mm/dd"
    for col, head in enumerate(DEFECT_HEADINGS, start=1):
        ws.cell(row=9, column=col, value=head)
    money = '"$"#,##0.00'
    ref = "DefectTable[[#This Row],[%s]]"
    formulas = {
        12: "%s*%s" % (ref % "Labour Hours", ref % "Labour Rate"),
        13: "ROUND(%s*1.1,2)" % (ref % "Material Net"),
        14: "%s+%s" % (ref % "Labour Cost", ref % "Material Cost"),
    }
    for row in (10, 11, 12):
        for col in (10, 11, 12, 13, 14):
            ws.cell(row=row, column=col).number_format = money
        for col, text in formulas.items():
            ws.cell(row=row, column=col, value="=" + text)
        ws.cell(row=row, column=16).number_format = "yyyy/mm/dd"
    table = Table(displayName="DefectTable", ref="A9:P12")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    table._initialise_columns()
    for idx, col in enumerate(table.tableColumns):
        col.name = DEFECT_HEADINGS[idx]
        if idx + 1 in formulas:
            col.calculatedColumnFormula = TableFormula(attr_text=formulas[idx + 1])
    ws.add_table(table)
    dv = DataValidation(type="list", formula1="List!$A$1:$A$4", allow_blank=True)
    dv.add("G10:G12")
    ws.add_data_validation(dv)
    wb.active = 1
    return wb


def _quote() -> Workbook:
    """A customer's defect sheet with cost input columns and three formula columns in a one-row Excel table."""
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "Instructions"
    ws0["A1"] = "Price each defect in the table on the Quote sheet. Do not change the formula columns."
    ws = wb.create_sheet("Quote")
    for row, label in ((3, "Work order"), (4, "Date"), (5, "Contract"), (6, "Site")):
        ws.cell(row=row, column=1, value=label).font = Font(bold=True)
    ws["B4"].number_format = "yyyy/mm/dd"
    for col, head in enumerate(QUOTE_HEADINGS, start=1):
        ws.cell(row=8, column=col, value=head)
    money = '"$"#,##0.00'
    ref = "QuoteTable[[#This Row],[%s]]"
    formulas = {
        22: "%s*%s" % (ref % "Labour Hours", ref % "Labour Rate per Hour"),
        23: "%s*%s" % (ref % "Material Qty", ref % "Material Unit Cost"),
        24: "%s+%s+%s+%s" % (ref % "SOR Rate Applied", ref % "Total Labour", ref % "Total Material",
                             ref % "Equipment Hire"),
    }
    for col in (14, 16, 18, 19, 22, 23, 24):
        ws.cell(row=9, column=col).number_format = money
    for col, text in formulas.items():
        ws.cell(row=9, column=col, value="=" + text)
    table = Table(displayName="QuoteTable", ref="A8:X9")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    table._initialise_columns()
    for idx, col in enumerate(table.tableColumns):
        col.name = QUOTE_HEADINGS[idx]
        if idx + 1 in formulas:
            col.calculatedColumnFormula = TableFormula(attr_text=formulas[idx + 1])
    ws.add_table(table)
    wb.active = 1
    return wb


# ---- sheet XML edits (the "looks like Excel" part) ----

def _excel_shape(xml: str, uid: int) -> str:
    xml = xml.replace(f'<worksheet xmlns="{MAIN_NS}">', f'<worksheet xmlns="{MAIN_NS}" {EXTRA_NS} xr:uid="{_uid(uid)}">', 1)
    xml = re.sub(r"<row ([^>]*?)(/?)>", lambda m: f'<row {m.group(1)} x14ac:dyDescent="0.25"{m.group(2)}>', xml)
    return xml


X14_LIST = (
    '<extLst><ext uri="{CCE6A557-97BC-4a89-ADB6-D9C93CAAB3DF}" '
    'xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
    '<x14:dataValidations xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main" count="1">'
    '<x14:dataValidation type="list" allowBlank="1" showInputMessage="1" showErrorMessage="1">'
    "<x14:formula1><xm:f>Lists!$A$1:$A$4</xm:f></x14:formula1><xm:sqref>R11</xm:sqref>"
    "</x14:dataValidation></x14:dataValidations></ext></extLst>"
)


def _handover_sheet(xml: str) -> str:
    xml = _excel_shape(xml, 1)
    assert "</worksheet>" in xml and "<extLst" not in xml
    return xml.replace("</worksheet>", X14_LIST + "</worksheet>")


def _defects_sheet(xml: str) -> str:
    xml = _excel_shape(xml, 2)
    # Total column (N): rows 10 to 12 share one formula (master on row 10), as Excel can write them.
    master = re.search(r'<c r="N10"([^>]*)><f>(.*?)</f>(<v\s*/>|<v></v>)?</c>', xml)
    assert master, "N10 formula not found"
    text = master.group(2)
    xml = xml.replace(master.group(0), f'<c r="N10"{master.group(1)}><f t="shared" ref="N10:N12" si="0">{text}</f></c>')
    for row in (11, 12):
        m = re.search(rf'<c r="N{row}"([^>]*)><f>.*?</f>(<v\s*/>|<v></v>)?</c>', xml)
        assert m, f"N{row} formula not found"
        xml = xml.replace(m.group(0), f'<c r="N{row}"{m.group(1)}><f t="shared" si="0"/></c>')
    return xml


def _rewrite(data: bytes, edits: dict[str, callable]) -> bytes:
    """Same parts in the same order, with fixed timestamps; the named parts edited."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            blob = src.read(info.filename)
            if info.filename in edits:
                blob = edits[info.filename](blob.decode("utf-8")).encode("utf-8")
            zi = zipfile.ZipInfo(info.filename, ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = info.external_attr
            dst.writestr(zi, blob)
    return out.getvalue()


def _save(wb: Workbook) -> bytes:
    wb.properties.creator = "SARA fixture builder"
    wb.properties.created = FIXED_TIME
    wb.properties.modified = FIXED_TIME
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _fixed_core(xml: str) -> str:
    """openpyxl stamps 'modified' with the save time; pin it so the output is byte-identical every run."""
    return re.sub(r"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)", r"\g<1>2026-01-01T00:00:00Z\g<2>", xml)


def build_handover() -> bytes:
    return _rewrite(_save(_handover()), {"xl/worksheets/sheet3.xml": _handover_sheet, "docProps/core.xml": _fixed_core})


def build_defects() -> bytes:
    return _rewrite(_save(_defects()), {"xl/worksheets/sheet2.xml": _defects_sheet, "docProps/core.xml": _fixed_core})


def build_quote() -> bytes:
    return _rewrite(_save(_quote()), {"xl/worksheets/sheet2.xml": lambda xml: _excel_shape(xml, 3),
                                      "docProps/core.xml": _fixed_core})


FILES = {
    "customer_quote_template.xlsx": build_quote,
    "customer_handover_template.xlsx": build_handover,
    "customer_defects_template.xlsx": build_defects,
}


def main(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name, build in FILES.items():
        (target / name).write_bytes(build())
        print("wrote", target / name)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent)
