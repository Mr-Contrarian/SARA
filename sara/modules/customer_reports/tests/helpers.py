"""Builders for the customer_reports tests (tests never write into tests/fixtures)."""
import io
import itertools

from django.core.files.base import ContentFile
from openpyxl import Workbook

from sara.core.tests.helpers import make_contract
from sara.modules.customer_reports.models import CustomerTemplate

_n = itertools.count(1)


def tiny_workbook(sheets=("Data",), heading_row=1, headings=("Ref", "Class", "Notes")) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for name in sheets:
        ws = wb.create_sheet(name)
        for i, h in enumerate(headings, start=1):
            ws.cell(row=heading_row, column=i, value=h)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def make_template(client=None, kind="asset_register", data=None, **kwargs) -> CustomerTemplate:
    client = client or make_contract().client
    data = data or tiny_workbook()
    kwargs.setdefault("name", f"Template {next(_n)}")
    kwargs.setdefault("sheet_name", "Data")
    tpl = CustomerTemplate(client=client, kind=kind, **kwargs)
    tpl.file.save(f"{kwargs['name']}.xlsx", ContentFile(data), save=False)
    tpl.save()
    return tpl
