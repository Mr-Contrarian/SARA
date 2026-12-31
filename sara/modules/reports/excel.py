"""Excel and CSV output of a report dict (data.py): the same rows and columns as the page."""
import csv
import io
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font

CSV_COLUMNS = ["contract_number", "client_wo", "contractor_wo", "asset_ref", "client_asset_id", "class", "sor_code",
               "client_group_code", "client_class_code", "frequency", "variant", "qty", "unit_price", "total", "kind"]


def money(value) -> str:
    return f"{value:,.2f}"


def cell_text(value) -> str:
    """How the page shows a cell: money with two decimals and thousands separators, dates as ISO."""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return money(value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def workbook_bytes(report: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = report["title"][:31]
    ws.append([report["title"]])
    ws["A1"].font = Font(bold=True, size=14)
    if report["subtitle"]:
        ws.append([report["subtitle"]])
    if report["banner"]:
        ws.append([report["banner"]])
    for section in report["sections"]:
        ws.append([])
        if section["heading"]:
            ws.append([section["heading"]])
            ws.cell(ws.max_row, 1).font = Font(bold=True)
        ws.append(section["columns"])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
        for i, row in enumerate(section["rows"]):
            ws.append(["" if v is None else v for v in row])
            for c in ws[ws.max_row]:
                if isinstance(c.value, Decimal):
                    c.number_format = "#,##0.00"
                if i in section["bold"]:
                    c.font = Font(bold=True)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def billing_csv(lines: list[dict]) -> bytes:
    """UTF-8 with BOM, comma separated, header row, one row per billing line (brief 6.7)."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(CSV_COLUMNS)
    for x in lines:
        writer.writerow([x["contract_number"], x["client_wo"], x["contractor_wo"], x["asset_ref"], x["client_asset_id"],
                         x["class_name"], x["sor_code"], x["client_group_code"], x["client_class_code"], x["frequency_code"],
                         x["rate_variant"], x["qty"], x["unit_price"], x["total"], x["kind"]])
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")
