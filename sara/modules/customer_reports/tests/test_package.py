"""The package-level fill: what changes, and what stays byte for byte (stage 4a3 brief 3, 10.3, 10.12, 10.13)."""
import re

import pytest

from sara.modules.customer_reports import package
from sara.modules.customer_reports.errors import FillRefused

from .pkg_helpers import build_package, read_parts


def T(s):
    return ("text", s)


def N(s):
    return ("num", s)


def fill(data, n, **kw):
    cols = {"A": [T(f"R{i}") for i in range(n)], "B": [T("cls")] * n, "D": [N(str(i)) for i in range(n)]}
    cols.update(kw.pop("columns", {}))
    return package.fill_package(data, "Data", 5, kw.pop("header", {"B2": T("Demo job")}), cols)


def test_shift_formula_a1_references():
    assert package.shift_formula("SUM(Q10,T10)", 2) == "SUM(Q12,T12)"
    assert package.shift_formula("$Q$10+Q$10+$Q10", 2) == "$Q$10+Q$10+$Q12"
    assert package.shift_formula('IF(A1="B1",Lists!$A$1,Lists!A1)', 3) == 'IF(A4="B1",Lists!$A$1,Lists!A4)'
    assert package.shift_formula("T[[#This Row],[Ref]]&TBLX[@Q1]&LOG10(A1)", 1) == (
        "T[[#This Row],[Ref]]&TBLX[@Q1]&LOG10(A2)")
    assert package.shift_formula("'My Sheet'!A5+B:B", 1) == "'My Sheet'!A6+B:B"
    assert package.shift_formula("C5", 1, col_off=1) == "D6"


def test_in_place_fill_keeps_every_other_part_and_sets_calc_on_load():
    data = build_package()
    out, report = fill(data, 2)
    before, after = read_parts(data), read_parts(out)
    assert list(before) == list(after)  # entry order kept
    changed = {n for n in before if before[n] != after[n]}
    assert changed == {"xl/worksheets/sheet2.xml", "xl/workbook.xml"}
    assert b'fullCalcOnLoad="1"' in after["xl/workbook.xml"]
    assert after["xl/workbook.xml"].replace(b' fullCalcOnLoad="1"', b"") == before["xl/workbook.xml"]
    sheet = after["xl/worksheets/sheet2.xml"].decode()
    assert "<t>Demo job</t>" in sheet and "<t>R1</t>" in sheet
    assert report["rows_written"] == 2 and report["table"] == "" and report["formula_columns"] == ["C", "E"]
    assert '<f t="shared" ref="C5:C7" si="0">SUM(E5,F5)+$G$1</f>' in sheet  # template formulas untouched
    orig = before["xl/worksheets/sheet2.xml"].decode()
    assert sheet.split("<sheetData>")[0] == orig.split("<sheetData>")[0]
    assert sheet.split("</sheetData>")[1] == orig.split("</sheetData>")[1]


def test_header_style_kept_and_new_row_created():
    out, _ = fill(build_package(), 1, header={"B2": T("x"), "C9": N("4")})
    sheet = read_parts(out)["xl/worksheets/sheet2.xml"].decode()
    assert '<c r="B2" s="2" t="inlineStr"><is><t>x</t></is></c>' in sheet
    assert '<row r="9"><c r="C9" s="6"><v>4</v></c></row>' in sheet  # style of the column's first data row


def test_growth_copies_last_row_expands_shared_formula_and_grows_ranges():
    data = build_package()
    out, report = fill(data, 6)  # rows 5..10; template data rows 5..7
    parts = read_parts(out)
    sheet = parts["xl/worksheets/sheet2.xml"].decode()
    assert report["table"] == "T: A4:D7 -> A4:D10"
    assert report["last_row"] == 10
    table = parts["xl/tables/table1.xml"].decode()
    assert 'ref="A4:D10"' in table and '<autoFilter ref="A4:D10"/>' in table
    # shared formula expanded on the copy, relative refs shifted, $G$1 absolute, structured ref as is
    assert '<c r="C10" s="6"><f>SUM(E10,F10)+$G$1</f></c>' in sheet
    assert '<c r="E10" s="9"><f>T[[#This Row],[Ref]]&amp;A10</f></c>' in sheet
    # validation, conditional formatting and the x14 list grow; whole-column / unrelated ranges do not
    assert 'sqref="B5:B10 D1:D9"' in sheet
    assert 'sqref="A7:A10 B1:B1048576"' in sheet
    assert "<xm:sqref>D5:D10</xm:sqref>" in sheet
    assert '<dimension ref="A2:F10"/>' in sheet
    orig = read_parts(data)["xl/worksheets/sheet2.xml"].decode()
    assert sheet.split("<dimension")[0] == orig.split("<dimension")[0]
    assert "<x14:formula1><xm:f>Notes!$A$1:$A$3</xm:f></x14:formula1>" in sheet
    assert sheet.count('x14ac:dyDescent="0.25"') >= 8  # copied rows keep the original's attributes
    assert parts["xl/worksheets/sheet1.xml"] == read_parts(data)["xl/worksheets/sheet1.xml"]


def test_fewer_rows_than_template_leaves_the_rest_and_the_table():
    data = build_package()
    out, report = fill(data, 1)
    before, after = read_parts(data), read_parts(out)
    assert report["table"] == "" and after["xl/tables/table1.xml"] == before["xl/tables/table1.xml"]
    assert '<c r="A6" s="4"/>' in after["xl/worksheets/sheet2.xml"].decode()  # row 6 as in the template


def test_totals_row_moves_with_the_table():
    out, report = fill(build_package(totals=True), 6)
    parts = read_parts(out)
    sheet = parts["xl/worksheets/sheet2.xml"].decode()
    assert report["table"] == "T: A4:D8 -> A4:D11"  # data 5-10, totals row 11
    assert '<row r="11"><c r="A11" s="8" t="inlineStr"><is><t>Total</t></is></c>' in sheet
    assert "SUBTOTAL(109,T[Total])" in sheet
    assert not re.search(r'<row r="8"[^>]*><c r="A8" s="8"', sheet)  # row 8 is a data row now
    table = parts["xl/tables/table1.xml"].decode()
    assert 'ref="A4:D11" totalsRowCount="1"' in table and '<autoFilter ref="A4:D10"/>' in table


def test_content_below_the_data_area_is_refused_only_when_rows_are_needed():
    data = build_package(below=True)
    fill(data, 3)  # fits: no growth, no refusal
    with pytest.raises(FillRefused) as exc:
        fill(data, 4)
    assert str(exc.value) == "The template has content below row 7; move it or add rows to the template."


def test_no_table_sheet_grows_without_a_table():
    out, report = fill(build_package(table=False), 5)
    assert report["table"] == "" and report["last_row"] == 9
    assert 'sqref="B5:B9 D1:D9"' in read_parts(out)["xl/worksheets/sheet2.xml"].decode()


def test_unknown_sheet_is_refused():
    with pytest.raises(FillRefused, match="The file has no sheet 'Nope'."):
        package.fill_package(build_package(), "Nope", 5, {}, {})


def test_whitespace_text_is_preserved_and_escaped():
    out, _ = fill(build_package(), 1, columns={"A": [T(" a & b ")]})
    assert '<t xml:space="preserve"> a &amp; b </t>' in read_parts(out)["xl/worksheets/sheet2.xml"].decode()


def test_values_for_a_formula_column_are_never_written_in_template_or_copied_rows():
    """Brief 3.8: a formula in the first data row means SARA never writes the column, in rows it fills and rows it copies."""
    out, report = fill(build_package(), 6, columns={"C": [N("777")] * 6, "E": [T("zzz")] * 6})  # rows 5..10, template 5..7
    sheet = read_parts(out)["xl/worksheets/sheet2.xml"].decode()
    assert report["formula_columns"] == ["C", "E"]
    assert "777" not in sheet and "zzz" not in sheet
    for row_no in range(5, 11):
        for letter in "CE":
            cell = re.search(rf'<c r="{letter}{row_no}"[^>]*>.*?</c>', sheet).group(0)
            assert "<f" in cell and "<is>" not in cell, cell  # formula kept, no value written
    assert "<f>SUM(E10,F10)+$G$1</f>" in sheet  # the copied row's formula, not a value
