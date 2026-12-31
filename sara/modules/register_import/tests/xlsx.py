"""Small helpers that build workbooks for the register import tests."""
import io

from openpyxl import Workbook


def workbook(rows, sheet="Register", title_rows=0, extra_sheets=(), keep_vba=False):
    """Bytes of an .xlsx whose `sheet` holds `rows` (the first is the heading row) below `title_rows` blank-ish
    rows. A row may hold Python values or strings starting with `=` (formulas, no saved value)."""
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for i in range(title_rows):
        ws.append([f"Title {i + 1}"] if i == 0 else [])
    for row in rows:
        ws.append(list(row))
    for name in extra_sheets:
        wb.create_sheet(name)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
