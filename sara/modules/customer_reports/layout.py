"""What the editor shows of a template file: its columns with their headings (stage 4a3 brief 5).

openpyxl is used here only to read headings and to see which first-data-row cells hold formulas.
"""
from __future__ import annotations

import io

from openpyxl import load_workbook

from . import xlsx


def read_columns(data: bytes, sheet_name: str, first_data_row: int) -> list[dict]:
    """One dict per column from A to the last non-empty cell of the heading row (first_data_row - 1).

    {"letter", "heading", "formula"}: formula is True when the first data row's cell holds a formula
    (a formula column, which SARA never writes). A missing sheet or heading row gives an empty list.
    """
    heading_row = first_data_row - 1
    if heading_row < 1:
        return []
    wb = load_workbook(io.BytesIO(data), read_only=False, data_only=False, keep_links=False)
    try:
        if sheet_name not in wb.sheetnames:
            return []
        ws = wb[sheet_name]
        last = 0
        for cell in ws[heading_row]:
            if cell.value not in (None, ""):
                last = max(last, cell.column or 0)
        out = []
        for n in range(1, last + 1):
            head = ws.cell(row=heading_row, column=n).value
            first = ws.cell(row=first_data_row, column=n)
            formula = first.data_type == "f" or (isinstance(first.value, str) and first.value.startswith("="))
            out.append({"letter": xlsx.col_letters(n), "heading": "" if head is None else str(head).strip(),
                        "formula": formula})
        return out
    finally:
        wb.close()
