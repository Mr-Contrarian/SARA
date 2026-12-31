"""A small hand-written .xlsx package in the shape Excel writes (tests only; no openpyxl round trip)."""
import io
import zipfile

CT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    "</Types>"
)
ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
    "</Relationships>"
)
WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="Notes" sheetId="1" r:id="rId1"/><sheet name="Data" sheetId="2" r:id="rId2"/></sheets>'
    '<definedNames><definedName name="Lists">Notes!$A$1</definedName></definedNames>'
    '<calcPr calcId="191029"/></workbook>'
)
WB_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
    "</Relationships>"
)
NOTES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1"/>'
    '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Read me</t></is></c></row></sheetData></worksheet>'
)
SHEET_REL = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/table" Target="../tables/table1.xml"/>'
    "</Relationships>"
)
NS = ('xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
      'xmlns:x14ac="http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac" '
      'xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main" '
      'xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main" mc:Ignorable="x14ac"')


def _c(ref, s, text=None, f=None, v=None):
    attrs = f' r="{ref}"' + (f' s="{s}"' if s else "")
    if text is not None:
        return f'<c{attrs} t="inlineStr"><is><t>{text}</t></is></c>'
    if f is not None:
        return f"<c{attrs}>{f}" + (f"<v>{v}</v>" if v is not None else "") + "</c>"
    return f"<c{attrs}/>"


def data_sheet(table=True, totals=False, below=False, data_rows=3) -> str:
    """Rows 1-3 labels and header cells, row 4 headings (A Ref, B Class, C Total = formula, D Day), data from 5."""
    rows = [
        f'<row r="2" x14ac:dyDescent="0.25">{_c("A2", 1, "Job")}{_c("B2", 2)}</row>',
        f'<row r="4" x14ac:dyDescent="0.25">{_c("A4", 3, "Ref")}{_c("B4", 3, "Class")}{_c("C4", 3, "Total")}{_c("D4", 3, "Day")}</row>',
    ]
    for i in range(data_rows):
        r = 5 + i
        if i == 0:
            f = '<f t="shared" ref="C5:C7" si="0">SUM(E5,F5)+$G$1</f>'
        else:
            f = f'<f t="shared" si="0"/>'
        rows.append(
            f'<row r="{r}" spans="1:6" x14ac:dyDescent="0.25">{_c(f"A{r}", 4)}{_c(f"B{r}", 5)}'
            f'{_c(f"C{r}", 6, f=f, v=0)}{_c(f"D{r}", 7)}'
            f'{_c(f"E{r}", 9, f="<f>T[[#This Row],[Ref]]&amp;A" + str(r) + "</f>", v="x")}</row>')
    end = 4 + data_rows
    if totals:
        rows.append(f'<row r="{end + 1}">{_c(f"A{end + 1}", 8, "Total")}{_c(f"C{end + 1}", 8, f="<f>SUBTOTAL(109,T[Total])</f>", v=0)}</row>')
        end += 1
    if below:
        rows.append(f'<row r="{end + 2}">{_c(f"A{end + 2}", 0, "Footnote")}</row>')
    last = 4 + data_rows
    table_ref = f"A4:D{end if totals else last}"
    tail = (
        f'<dataValidations count="1"><dataValidation type="list" allowBlank="1" sqref="B5:B{last} D1:D9">'
        f"<formula1>\"Low,High\"</formula1></dataValidation></dataValidations>"
        f'<conditionalFormatting sqref="A{last}:A{last} B1:B1048576"><cfRule type="expression" dxfId="0" priority="1"><formula>$A{last}=1</formula></cfRule></conditionalFormatting>'
        + ('<tableParts count="1"><tablePart r:id="rId1"/></tableParts>' if table else "")
        + '<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}" xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
        f'<x14:dataValidations count="1"><x14:dataValidation type="list"><x14:formula1><xm:f>Notes!$A$1:$A$3</xm:f></x14:formula1>'
        f"<xm:sqref>D5:D{last}</xm:sqref></x14:dataValidation></x14:dataValidations></ext></extLst>"
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<worksheet {NS}><dimension ref="A2:F{end + (2 if below else 0)}"/>'
        '<sheetViews><sheetView workbookViewId="0"><selection activeCell="A5" sqref="A5"/></sheetView></sheetViews>'
        f'<sheetData>{"".join(rows)}</sheetData>{tail}</worksheet>'
    ), table_ref


def table_xml(ref: str, totals: bool) -> str:
    af_end = ref.split(":")[1]
    if totals:
        row = int(af_end[1:])
        af_end = f"D{row - 1}"
    extra = ' totalsRowCount="1"' if totals else ""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<table xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" id="1" name="T" displayName="T" '
        f'ref="{ref}"{extra}>'
        f'<autoFilter ref="A4:{af_end}"/><tableColumns count="4"><tableColumn id="1" name="Ref"/>'
        '<tableColumn id="2" name="Class"/><tableColumn id="3" name="Total"/><tableColumn id="4" name="Day"/>'
        "</tableColumns></table>"
    )


def build_package(table=True, totals=False, below=False, data_rows=3) -> bytes:
    sheet, ref = data_sheet(table, totals, below, data_rows)
    parts = [
        ("[Content_Types].xml", CT), ("_rels/.rels", ROOT_RELS), ("xl/workbook.xml", WORKBOOK),
        ("xl/_rels/workbook.xml.rels", WB_RELS), ("xl/worksheets/sheet1.xml", NOTES),
        ("xl/worksheets/sheet2.xml", sheet),
    ]
    if table:
        parts += [("xl/worksheets/_rels/sheet2.xml.rels", SHEET_REL), ("xl/tables/table1.xml", table_xml(ref, totals))]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in parts:
            zf.writestr(name, text)
    return out.getvalue()


def read_parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {n: zf.read(n) for n in zf.namelist()}
