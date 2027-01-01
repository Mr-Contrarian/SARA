"""The two committed fixtures (stage 4a3 brief 6, clarification 10.14). Tests never write into tests/fixtures."""
import importlib.util
import io
import zipfile
from pathlib import Path

import pytest
from openpyxl import load_workbook

FIXTURES = Path(__file__).resolve().parents[4] / "tests" / "fixtures"
HANDOVER = FIXTURES / "customer_handover_template.xlsx"
DEFECTS = FIXTURES / "customer_defects_template.xlsx"


def part(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read(name).decode("utf-8")


def sheet_part(path, title):
    """The package part holding the sheet called `title` (workbook order = sheetN order for these fixtures)."""
    wb = load_workbook(path)
    return f"xl/worksheets/sheet{wb.sheetnames.index(title) + 1}.xml"


def builder():
    spec = importlib.util.spec_from_file_location("build_customer_templates", FIXTURES / "build_customer_templates.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("path, title", [(HANDOVER, "Asset Data"), (DEFECTS, "Defects")])
def test_sheet_xml_looks_like_excel(path, title):
    xml = part(path, sheet_part(path, title))
    assert 'mc:Ignorable="x14ac xr xr2 xr3"' in xml
    for ns in ("xmlns:x14ac=", "xmlns:xr=", "xmlns:xr2=", "xmlns:xr3=", "xmlns:mc="):
        assert ns in xml
    assert "xr:uid=" in xml.split(">", 1)[0] + ">"
    assert 'x14ac:dyDescent="0.25"' in xml


def test_handover_layout():
    wb = load_workbook(HANDOVER)
    assert wb.sheetnames == ["Version", "Instructions", "Asset Data", "Lists"]
    assert wb["Lists"].sheet_state == "hidden"
    ws = wb["Asset Data"]
    assert [ws.cell(row=r, column=1).value for r in (4, 5, 6)] == ["Job title", "Contractor", "Visit date"]
    assert {str(m) for m in ws.merged_cells.ranges} >= {"B4:D4", "B5:D5", "B6:D6"}
    assert ws["B8"].value == '=B5&" - "&B4&" - "&B6'
    assert ws["AE9"].value
    heads = [c.value for c in ws[10]]
    assert len(heads) == 36 and heads[-1] == "Remarks"
    pairs = [h for h in heads if h.startswith("Updated ") and h[len("Updated "):] in heads]
    assert len(pairs) >= 4
    assert ws["Q11"].number_format == "yyyy/mm/dd"
    assert "AssetStatuses" in wb.defined_names
    assert [wb["Lists"].cell(row=i, column=1).value for i in range(1, 5)] == ["In service", "Out of service", "Faulty", "Disposed"]


def test_handover_x14_dropdown_is_the_last_child():
    xml = part(HANDOVER, sheet_part(HANDOVER, "Asset Data"))
    assert xml.rstrip().endswith("</ext></extLst></worksheet>")
    assert "<x14:dataValidation " in xml and "<xm:f>Lists!$A$1:$A$4</xm:f>" in xml and "<xm:sqref>R11</xm:sqref>" in xml
    assert "<dataValidation" not in xml.replace("<x14:dataValidation", "")


def test_defects_layout():
    wb = load_workbook(DEFECTS)
    assert wb.sheetnames == ["Instructions", "Defects", "List"]
    assert wb["List"].sheet_state == "hidden"
    ws = wb["Defects"]
    assert [ws.cell(row=r, column=1).value for r in (4, 5, 6, 7)] == ["Job number", "Date", "Agreement", "Location"]
    table = ws.tables["DefectTable"]
    assert table.ref == "A9:P12"
    assert [c.value for c in ws[9]][:3] == ["Defect No", "Barcode", "Description"]
    assert str(ws.data_validations.dataValidation[0].sqref) == "G10:G12"


def test_defects_table_formulas_and_shared_formula():
    xml = part(DEFECTS, sheet_part(DEFECTS, "Defects"))
    table = part(DEFECTS, "xl/tables/table1.xml")
    assert table.count("<calculatedColumnFormula>") == 3
    assert "DefectTable[[#This Row],[Labour Hours]]" in xml
    assert xml.count('t="shared"') == 3 and 'ref="N10:N12" si="0"' in xml
    assert "#,##0.00" in part(DEFECTS, "xl/styles.xml")


def test_build_script_is_deterministic(tmp_path):
    module = builder()
    module.main(tmp_path)
    for name in ("customer_handover_template.xlsx", "customer_defects_template.xlsx", "customer_quote_template.xlsx"):
        assert (tmp_path / name).read_bytes() == (FIXTURES / name).read_bytes()


def test_fixtures_open_in_openpyxl_and_have_no_example_data():
    for path, title, first in ((HANDOVER, "Asset Data", 11), (DEFECTS, "Defects", 10)):
        ws = load_workbook(io.BytesIO(path.read_bytes()))[title]
        values = [c.value for row in ws.iter_rows(min_row=first) for c in row if c.value is not None]
        assert all(isinstance(v, str) and v.startswith("=") for v in values)
