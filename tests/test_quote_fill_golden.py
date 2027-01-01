"""Stage 4c-2 section 4.1: a fictional customer quote template (cost columns, three formula columns, an Excel table)
filled from a quote with labour, part, remedial and hire lines on two defects; cell values match a golden file."""
import datetime
import io
import json
import re
import pathlib
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from openpyxl import load_workbook

from sara.modules.customer_reports import api as cr_api
from sara.modules.customer_reports.models import CustomerTemplate, TemplateColumn, TemplateHeaderCell
from sara.modules.customer_reports.tests.pkg_helpers import read_parts
from sara.modules.quotes import builder

from .test_quote_builder import defect, rate, role, world, wt

pytestmark = pytest.mark.django_db

HERE = pathlib.Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "customer_quote_template.xlsx"
GOLDEN = HERE / "golden" / "customer_quote_fill.json"
COLUMNS = {
    "B": "asset_ref", "C": "barcode", "D": "description", "E": "manufacturer", "G": "location_path",
    "H": "description", "J": "severity_label", "K": "defect_category", "L": "quote_sor_code",
    "M": "quote_sor_description", "N": "quote_sor_rate", "O": "quote_labour_hours", "P": "quote_labour_rate",
    "Q": "quote_material_qty", "R": "quote_material_unit_cost", "S": "quote_hire", "T": "quote_parts_description",
    "U": "quote_when",
}
NUMERIC = set("NOPQRS")
HEADER = {"B3": "quote_client_ref", "B4": "quote_issued_on", "B5": "contract_number", "B6": "site_name"}
TOKENISED = {"B3": "<ref>", "B5": "<contract>", "B6": "<site>", "B9": "<asset>", "B10": "<asset>"}


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def two_defect_quote():
    """Defect 1: a remedial line, labour lines at two rates, two parts, hire. Defect 2: one labour line, one part."""
    contract, site, level = world(markup="10")
    rl = rate(contract, "100.00")
    d1 = defect(site, level, description="Lens cracked")
    d2 = defect(site, level, description="Bracket loose")
    q = builder.create_quote(contract, site, [d1.pk, d2.pk])
    normal = wt("Normal").pk
    builder.add_line(q, "remedial", defect_id=d1.pk, qty="1", rate_line_id=rl.pk)
    builder.add_line(q, "labour", defect_id=d1.pk, role_id=role("80", "1").pk, work_type_id=normal, hours="2")
    builder.add_line(q, "labour", defect_id=d1.pk, role_id=role("100", "1").pk, work_type_id=normal, hours="1")
    builder.add_line(q, "part", defect_id=d1.pk, description="Lens", qty="1", cost="10.00")
    builder.add_line(q, "part", defect_id=d1.pk, description="Bracket", qty="1", cost="20.00")
    builder.add_line(q, "hire", defect_id=d1.pk, description="Lift", qty="1", cost="50.00")
    builder.set_when_completed(q, d1.pk, "Next quarterly visit")
    builder.add_line(q, "labour", defect_id=d2.pk, role_id=role("80", "1").pk, work_type_id=normal, hours="1.5")
    builder.add_line(q, "part", defect_id=d2.pk, description="Screws", qty="4", cost="2.50")
    builder.update_header(q, client_ref="PO-QT1", notes="")
    builder.issue(q, datetime.date(2027, 1, 4))  # a fixed date: the golden must not depend on the clock
    return site, q


def template(site):
    tpl = CustomerTemplate(client=site.client, name="Customer quote", kind="quote", sheet_name="Quote", first_data_row=9)
    tpl.file.save("quote.xlsx", ContentFile(FIXTURE.read_bytes()), save=False)
    tpl.save()
    for letter, key in COLUMNS.items():
        TemplateColumn.objects.create(template=tpl, letter=letter, source_key=key,
                                      output_type="number" if letter in NUMERIC else "text")
    for cell, key in HEADER.items():
        TemplateHeaderCell.objects.create(template=tpl, cell=cell, source_key=key)
    return tpl


def cells_of(blob):
    ws = load_workbook(io.BytesIO(blob))["Quote"]
    out = {}
    for row in ws.iter_rows(min_row=1, max_row=12):
        for c in row:
            v = c.value
            if v is None:
                continue
            out[c.coordinate] = "<date>" if hasattr(v, "isoformat") else float(v) if isinstance(v, Decimal) else v
    return out


def test_quote_fill_on_customer_template_matches_golden(update_golden):
    site, q = two_defect_quote()
    blob, report = cr_api.fill(template(site).pk, {"quote_id": q.pk})
    cells = cells_of(blob)
    for coord, token in TOKENISED.items():
        assert coord in cells
        cells[coord] = token
    for coord, v in cells.items():  # the location path starts with a generated level name
        if isinstance(v, str) and coord[0] == "G" and coord[1:] in ("9", "10"):
            cells[coord] = "<location>"
    text = json.dumps({"cells": cells, "notes": sorted(re.sub(r"\(A\d+\)", "(<asset>)", n) for n in report["notes"]), "rows_written": report["rows_written"]},
                      indent=1, sort_keys=True) + "\n"
    if update_golden:
        GOLDEN.write_text(text, encoding="utf-8")
    assert GOLDEN.exists(), "golden file missing: run pytest --update-golden and tell Caleb"
    assert text == GOLDEN.read_text(encoding="utf-8")


def test_quote_fill_keeps_formulas_and_resizes_the_table():
    site, q = two_defect_quote()
    blob, report = cr_api.fill(template(site).pk, {"quote_id": q.pk})
    cells = cells_of(blob)
    for col in "VWX":  # SARA never writes the formula columns; the template's are carried down
        assert cells[f"{col}9"].startswith("=") and cells[f"{col}10"].startswith("=")
    assert cells["V10"] == cells["V9"] and "QuoteTable[[#This Row],[Labour Hours]]" in cells["V10"]
    table = read_parts(blob)["xl/tables/table1.xml"].decode()
    assert 'ref="A8:X10"' in table and table.count("<calculatedColumnFormula>") == 3
    assert report["rows_written"] == 2


def test_quote_fill_report_notes_the_mixed_rate_and_several_parts():
    site, q = two_defect_quote()
    _blob, report = cr_api.fill(template(site).pk, {"quote_id": q.pk})
    notes = " | ".join(report["notes"])
    assert "different rates" in notes and "several part lines" in notes
    cells = cells_of(_blob)
    # row 9 is the first defect on the quote: (2 x 80 + 1 x 100) / 3 hours = 86.67; parts 10 + 20 + 10% markup = 33.00
    assert float(cells["P9"]) == 86.67 and float(cells["O9"]) == 3.0
    assert float(cells["Q9"]) == 1.0 and float(cells["R9"]) == 33.0
    assert float(cells["Q10"]) == 4.0 and float(cells["R10"]) == 2.75
