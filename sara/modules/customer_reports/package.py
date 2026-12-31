"""Package-level fill of a customer's .xlsx (stage 4a3 brief 3 and 10.3).

The template's zip package is read with ElementTree where structure is needed and written by string
splicing: only the filled sheet part, a table part on that sheet and `xl/workbook.xml` (calcPr) change; every
other part keeps its decompressed bytes and the zip entry order. Root elements are never re-serialised and no
namespace is registered, so prefixes and `mc:Ignorable` stay as the customer's Excel wrote them.

Cell values come in typed: None (leave the cell empty), ("text", str) or ("num", str of a number).
"""
from __future__ import annotations

import io
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, unescape

from . import xlsx
from .errors import FillRefused

ATTR_RE = re.compile(r"""([\w:.-]+)\s*=\s*"([^"]*)\"""")
ROW_RE = re.compile(r"<(?P<p>(?:\w+:)?)row\b(?P<attrs>[^>]*?)(?:/>|>(?P<inner>.*?)</(?P=p)row>)", re.S)
CELL_RE = re.compile(r"<(?P<p>(?:\w+:)?)c\b(?P<attrs>[^>]*?)(?:/>|>(?P<inner>.*?)</(?P=p)c>)", re.S)
F_RE = re.compile(r"<(?P<p>(?:\w+:)?)f\b(?P<attrs>[^>]*?)(?:/>|>(?P<text>.*?)</(?P=p)f>)", re.S)
HAS_CONTENT_RE = re.compile(r"<(?:\w+:)?(?:f|is)\b|<(?:\w+:)?v>\s*[^<\s]")
HAS_FORMULA_RE = re.compile(r"<(?:\w+:)?f\b")
REF_RE = re.compile(r"(?<![A-Za-z0-9_.])(\$?)([A-Z]{1,3})(\$?)([0-9]{1,7})(?![A-Za-z0-9_(.\[])")
RANGE_RE = re.compile(r"^([A-Z]{1,3})([0-9]+)(?::([A-Z]{1,3})([0-9]+))?$")
SQREF_ATTR_RE = re.compile(
    r"(<(?:\w+:)?(?:dataValidation|conditionalFormatting)\b[^>]*?\bsqref=\")([^\"]*)(\")")
XM_SQREF_RE = re.compile(r"(<(?:\w+:)?sqref>)([^<]*)(</(?:\w+:)?sqref>)")

Value = tuple[str, str] | None


def below_message(n: int) -> str:
    return f"The template has content below row {n}; move it or add rows to the template."


# -- formulas -------------------------------------------------------------------------------------
def _shift_code(code: str, row_off: int, col_off: int) -> str:
    def one(m):
        dollar_c, col, dollar_r, row = m.groups()
        c, r = xlsx.col_number(col), int(row)
        if not dollar_c:
            c += col_off
        if not dollar_r:
            r += row_off
        if not (1 <= c <= xlsx.MAX_COL and 1 <= r <= xlsx.MAX_ROW):
            return m.group(0)
        return f"{dollar_c}{xlsx.col_letters(c)}{dollar_r}{r}"

    return REF_RE.sub(one, code)


def shift_formula(formula: str, row_off: int, col_off: int = 0) -> str:
    """Shift the A1 references of a formula that carry no `$` before the row (or column) number.

    String literals, quoted sheet names and structured references (`[...]`) are left as they are.
    """
    out, buf, i, n = [], [], 0, len(formula)
    while i < n:
        ch = formula[i]
        if ch in "\"'":
            j = i + 1
            while j < n:
                if formula[j] == ch:
                    if j + 1 < n and formula[j + 1] == ch:
                        j += 2
                        continue
                    break
                j += 1
            out.append(_shift_code("".join(buf), row_off, col_off))
            buf = []
            out.append(formula[i:j + 1])
            i = j + 1
        elif ch == "[":
            depth, j = 0, i
            while j < n:
                depth += formula[j] == "["
                depth -= formula[j] == "]"
                j += 1
                if depth == 0:
                    break
            out.append(_shift_code("".join(buf), row_off, col_off))
            buf = []
            out.append(formula[i:j])
            i = j
        else:
            buf.append(ch)
            i += 1
    out.append(_shift_code("".join(buf), row_off, col_off))
    return "".join(out)


def shift_ref(ref: str, row_off: int) -> str:
    """Array formula `ref` attribute: every row moves."""
    def part(p):
        m = re.match(r"^([A-Z]+)([0-9]+)$", p)
        return f"{m.group(1)}{int(m.group(2)) + row_off}" if m else p

    return ":".join(part(p) for p in ref.split(":"))


def grow_sqref(value: str, last: int, new_last: int) -> str:
    """Grow each range of a multi-range sqref whose last row is `last`; whole-column and row-1048576 ranges stay."""
    out = []
    for token in value.split():
        m = RANGE_RE.match(token)
        if m:
            c1, r1, c2, r2 = m.groups()
            end_row = int(r2) if r2 else int(r1)
            if end_row == last and end_row != xlsx.MAX_ROW:
                token = f"{c1}{r1}:{c2 or c1}{new_last}"
        out.append(token)
    return " ".join(out)


# -- the sheet model -------------------------------------------------------------------------------
def _attrs(text: str) -> dict[str, str]:
    return {k: v for k, v in ATTR_RE.findall(text)}


def _render_attrs(attrs: dict[str, str]) -> str:
    return "".join(f' {k}="{v}"' for k, v in attrs.items())


@dataclass
class Cell:
    col: int
    attrs: dict
    inner: str = ""

    @property
    def style(self) -> str:
        return self.attrs.get("s", "")

    @property
    def has_formula(self) -> bool:
        return bool(HAS_FORMULA_RE.search(self.inner))

    @property
    def has_content(self) -> bool:
        return bool(HAS_CONTENT_RE.search(self.inner))


@dataclass
class Row:
    no: int
    attrs: dict
    cells: dict[int, Cell] = field(default_factory=dict)
    raw: str | None = None  # original text; None once changed or created

    @property
    def has_content(self) -> bool:
        return any(c.has_content for c in self.cells.values())


def _parse_rows(body: str) -> dict[int, Row]:
    rows: dict[int, Row] = {}
    for m in ROW_RE.finditer(body):
        attrs = _attrs(m.group("attrs"))
        no = int(attrs["r"])
        row = Row(no, attrs, raw=m.group(0))
        for cm in CELL_RE.finditer(m.group("inner") or ""):
            ca = _attrs(cm.group("attrs"))
            col = xlsx.col_number(re.match(r"[A-Z]+", ca["r"]).group(0))
            row.cells[col] = Cell(col, ca, cm.group("inner") or "")
        rows[no] = row
    return rows


class Sheet:
    def __init__(self, text: str, first_row: int):
        self.text = text
        m = re.search(r"<(?P<p>(?:\w+:)?)sheetData\b[^>]*?(?P<close>/>|>)", text)
        if m is None:
            raise FillRefused("The template's sheet has no data section.")
        self.p = m.group("p")
        self.head = text[:m.start()]
        self.open_tag = text[m.start():m.end()]
        if m.group("close") == "/>":
            self.open_tag = self.open_tag[:-2] + ">"
            body, self.tail = "", text[m.end():]
        else:
            end = text.index(f"</{self.p}sheetData>", m.end())
            body, self.tail = text[m.end():end], text[end + len(f"</{self.p}sheetData>"):]
        self.rows = _parse_rows(body)
        self.first_row = first_row
        self._masters: dict[str, tuple[int, int, str]] | None = None

    # -- cells --
    def row(self, no: int) -> Row:
        row = self.rows.get(no)
        if row is None:
            row = self.rows[no] = Row(no, {"r": str(no)})
        row.raw = None
        return row

    def style_at(self, row_no: int, col: int) -> str:
        cell = self.rows.get(row_no, Row(row_no, {})).cells.get(col)
        if cell is not None and cell.style:
            return cell.style
        base = self.rows.get(self.first_row)
        return base.cells[col].style if base is not None and col in base.cells else ""

    def set_value(self, row_no: int, col: int, value: Value) -> None:
        row = self.row(row_no)
        old = row.cells.get(col)
        style = old.style if old is not None and old.style else self.style_at(row_no, col)
        attrs = {"r": f"{xlsx.col_letters(col)}{row_no}"}
        if style:
            attrs["s"] = style
        inner = ""
        if value is not None:
            kind, payload = value
            if kind == "text":
                keep = ' xml:space="preserve"' if payload != payload.strip() else ""
                attrs["t"] = "inlineStr"
                inner = f"<{self.p}is><{self.p}t{keep}>{escape(payload)}</{self.p}t></{self.p}is>"
            else:
                inner = f"<{self.p}v>{payload}</{self.p}v>"
        row.cells[col] = Cell(col, attrs, inner)

    # -- shared formulas --
    def masters(self) -> dict[str, tuple[int, int, str]]:
        if self._masters is None:
            self._masters = {}
            for row in self.rows.values():
                for cell in row.cells.values():
                    fm = F_RE.search(cell.inner)
                    if fm is None:
                        continue
                    fa = _attrs(fm.group("attrs"))
                    if fa.get("t") == "shared" and fm.group("text"):
                        self._masters[fa.get("si", "")] = (row.no, cell.col, unescape(fm.group("text")))
        return self._masters

    def copied_formula_cell(self, src: Cell, new_row: int, old_row: int) -> Cell:
        """A copy of a formula cell for another row: refs shifted, shared formulas expanded, cached value dropped."""
        d = new_row - old_row
        fm = F_RE.search(src.inner)
        p = self.p
        attrs = {"r": f"{xlsx.col_letters(src.col)}{new_row}"}
        if src.style:
            attrs["s"] = src.style
        fa = _attrs(fm.group("attrs"))
        text = unescape(fm.group("text") or "")
        if fa.get("t") == "shared":
            master = self.masters().get(fa.get("si", ""))
            if master is None:
                return Cell(src.col, attrs, "")
            mrow, mcol, mtext = master
            f = f"<{p}f>{escape(shift_formula(mtext, new_row - mrow, src.col - mcol))}</{p}f>"
        else:
            kept = {k: v for k, v in fa.items() if k not in ("si",)}
            if "ref" in kept:
                kept["ref"] = shift_ref(kept["ref"], d)
            f = f"<{p}f{_render_attrs(kept)}>{escape(shift_formula(text, d))}</{p}f>"
        return Cell(src.col, attrs, f)

    # -- output --
    def render_row(self, row: Row) -> str:
        if row.raw is not None:
            return row.raw
        attrs = {k: v for k, v in row.attrs.items() if k != "spans"}
        attrs["r"] = str(row.no)
        ordered = {"r": attrs.pop("r"), **attrs}
        p = self.p
        cells = []
        for col in sorted(row.cells):
            c = row.cells[col]
            a = dict(c.attrs)
            a["r"] = f"{xlsx.col_letters(col)}{row.no}"
            if c.inner:
                cells.append(f"<{p}c{_render_attrs(a)}>{c.inner}</{p}c>")
            else:
                cells.append(f"<{p}c{_render_attrs(a)}/>")
        if not cells:
            return f"<{p}row{_render_attrs(ordered)}/>"
        return f"<{p}row{_render_attrs(ordered)}>{''.join(cells)}</{p}row>"

    def serialise(self) -> str:
        body = "".join(self.render_row(self.rows[n]) for n in sorted(self.rows))
        return f"{self.head}{self.open_tag}{body}</{self.p}sheetData>{self.tail}"


# -- package ----------------------------------------------------------------------------------------
def _sheet_path(zf: zipfile.ZipFile, name: str) -> str:
    parts = xlsx.sheet_parts(zf)
    if not parts:
        raise FillRefused("The template has no sheets.")
    if not name:
        return parts[0][1]
    for sheet_name, path in parts:
        if sheet_name == name:
            return path
    raise FillRefused(f"The file has no sheet '{name}'.")


def _tables(zf: zipfile.ZipFile, sheet_path: str) -> list[str]:
    rels = posixpath.join(posixpath.dirname(sheet_path), "_rels", posixpath.basename(sheet_path) + ".rels")
    if rels not in zf.namelist():
        return []
    out = []
    for rel in ET.fromstring(zf.read(rels)).iter(f"{{{xlsx.PKG_REL}}}Relationship"):
        if rel.get("Type", "").endswith("/table"):
            target = rel.get("Target", "")
            out.append(target.lstrip("/") if target.startswith("/")
                       else posixpath.normpath(posixpath.join(posixpath.dirname(sheet_path), target)))
    return out


@dataclass
class TableInfo:
    path: str
    text: str
    start_col: str
    end_col: str
    start_row: int
    end_row: int
    header_rows: int
    totals_rows: int
    name: str

    @property
    def data_first(self) -> int:
        return self.start_row + self.header_rows

    @property
    def data_last(self) -> int:
        return self.end_row - self.totals_rows


def _read_table(zf: zipfile.ZipFile, path: str) -> TableInfo | None:
    text = zf.read(path).decode("utf-8")
    root = ET.fromstring(text)
    m = RANGE_RE.match(root.get("ref", ""))
    if m is None or m.group(3) is None:
        return None
    c1, r1, c2, r2 = m.groups()
    return TableInfo(path, text, c1, c2, int(r1), int(r2), int(root.get("headerRowCount", "1")),
                     int(root.get("totalsRowCount", "0")), root.get("displayName") or root.get("name", ""))


def _calc_on_load(text: str) -> str:
    m = re.search(r"<calcPr\b[^>]*?/>", text)
    if m:
        tag = m.group(0)
        if "fullCalcOnLoad" in tag:
            new = re.sub(r'fullCalcOnLoad="[^"]*"', 'fullCalcOnLoad="1"', tag)
        else:
            new = tag[:-2].rstrip() + ' fullCalcOnLoad="1"/>'
        return text[:m.start()] + new + text[m.end():]
    prefix = re.search(r"<((?:\w+:)?)workbook\b", text).group(1)
    tag = f'<{prefix}calcPr fullCalcOnLoad="1"/>'
    for anchor in ("definedNames", "externalReferences", "functionGroups", "sheets"):
        m = re.search(rf"</{prefix}{anchor}>", text)
        if m:
            return text[:m.end()] + tag + text[m.end():]
    return text.replace(f"</{prefix}workbook>", tag + f"</{prefix}workbook>")


def _grow_dimension(head: str, rows: dict[int, Row]) -> str:
    m = re.search(r'(<(?:\w+:)?dimension\b[^>]*?\bref=")([^"]*)(")', head)
    if m is None:
        return head
    ref = m.group(2)
    parts = ref.split(":")
    try:
        first = re.match(r"^([A-Z]+)([0-9]+)$", parts[0])
        last = re.match(r"^([A-Z]+)([0-9]+)$", parts[-1])
        c1, r1, c2, r2 = xlsx.col_number(first.group(1)), int(first.group(2)), xlsx.col_number(last.group(1)), int(last.group(2))
    except (AttributeError, IndexError):
        return head
    for row in rows.values():
        if row.cells:
            r2 = max(r2, row.no)
            c2 = max(c2, max(row.cells))
            c1 = min(c1, min(row.cells))
        r1 = min(r1, row.no)
    new = f"{xlsx.col_letters(c1)}{r1}:{xlsx.col_letters(c2)}{r2}"
    if new == ref or (len(parts) == 1 and new == f"{parts[0]}:{parts[0]}"):
        return head
    return head[:m.start(2)] + new + head[m.end(2):]


def fill_package(data: bytes, sheet_name: str, first_row: int, header: dict[str, Value],
                 columns: dict[str, list[Value]]) -> tuple[bytes, dict]:
    """Write `header` (cell ref -> value) and `columns` (letter -> one value per data row) into the template.

    Returns the new package bytes and a report {rows_written, table, formula_columns, first_row, last_row}.
    """
    zf = xlsx.open_package(data)
    sheet_path = _sheet_path(zf, sheet_name)
    sheet = Sheet(zf.read(sheet_path).decode("utf-8"), first_row)
    n = max((len(v) for v in columns.values()), default=0)
    report: dict = {"rows_written": n, "table": "", "formula_columns": [], "first_row": first_row,
                    "last_row": first_row + n - 1 if n else None}
    changed: dict[str, bytes] = {}

    table = None
    for path in _tables(zf, sheet_path):
        info = _read_table(zf, path)
        if info is not None and info.data_first <= first_row <= info.data_last:
            table = info
            break

    if table is not None:
        last = table.data_last
        totals_row = sheet.rows.pop(table.end_row, None) if table.totals_rows else None
    else:
        totals_row = None
        last = max((no for no, r in sheet.rows.items() if no >= first_row and r.has_content), default=first_row)
    new_last = first_row + n - 1
    grow = n > 0 and new_last > last
    if grow:
        for no, row in sheet.rows.items():
            if no > last and row.has_content:
                raise FillRefused(below_message(last))

    # header cells
    for ref, value in header.items():
        letters, row_no = xlsx.split_cell(ref)
        sheet.set_value(row_no, xlsx.col_number(letters), value)

    # formula columns: a formula in the first data row means SARA never writes the column
    base = sheet.rows.get(first_row)
    formula_cols = {col for col, c in (base.cells.items() if base else []) if c.has_formula}
    report["formula_columns"] = sorted(xlsx.col_letters(c) for c in formula_cols)

    source = sheet.rows.get(last) if grow else None
    for i in range(n):
        row_no = first_row + i
        if row_no > last and source is not None:
            _extend_row(sheet, source, row_no)
        for letter, values in columns.items():
            col = xlsx.col_number(letter)
            if col in formula_cols or i >= len(values):
                continue
            sheet.set_value(row_no, col, values[i])

    if totals_row is not None:
        if grow:  # the totals row moves down with the table
            totals_row.no = new_last + 1
            totals_row.attrs["r"] = str(totals_row.no)
            totals_row.raw = None
        sheet.rows[totals_row.no] = totals_row

    # table, validations and conditional formatting grow with the data
    if grow:
        if table is not None:
            end = new_last + table.totals_rows
            old_ref = f"{table.start_col}{table.start_row}:{table.end_col}{table.end_row}"
            new_ref = f"{table.start_col}{table.start_row}:{table.end_col}{end}"
            text = re.sub(r'(<(?:\w+:)?table\b[^>]*?\sref=")[^"]*(")', lambda m: m.group(1) + new_ref + m.group(2),
                          table.text, count=1)
            text = re.sub(r'(<(?:\w+:)?autoFilter\b[^>]*?\sref=")[^"]*(")',
                          lambda m: f"{m.group(1)}{table.start_col}{table.start_row}:{table.end_col}{new_last}{m.group(2)}",
                          text, count=1)
            changed[table.path] = text.encode("utf-8")
            report["table"] = f"{table.name}: {old_ref} -> {new_ref}"
        sheet.tail = SQREF_ATTR_RE.sub(lambda m: m.group(1) + grow_sqref(m.group(2), last, new_last) + m.group(3), sheet.tail)
        sheet.tail = XM_SQREF_RE.sub(lambda m: m.group(1) + grow_sqref(m.group(2), last, new_last) + m.group(3), sheet.tail)
    sheet.head = _grow_dimension(sheet.head, sheet.rows)
    changed[sheet_path] = sheet.serialise().encode("utf-8")
    changed["xl/workbook.xml"] = _calc_on_load(zf.read("xl/workbook.xml").decode("utf-8")).encode("utf-8")

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zo:
        for info in zf.infolist():
            zi = zipfile.ZipInfo(info.filename, info.date_time)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zo.writestr(zi, changed.get(info.filename, None) if info.filename in changed else zf.read(info))
    return out.getvalue(), report


def _extend_row(sheet: Sheet, source: Row, row_no: int) -> None:
    """Make row `row_no` (below the data area) look like the last template data row: styles and formula cells.

    An existing (empty, styled) row keeps its own cells and row attributes; it only gains what it lacks.
    """
    existing = sheet.rows.get(row_no)
    row = sheet.row(row_no)
    if existing is None:
        row.attrs = {k: v for k, v in source.attrs.items() if k not in ("r", "spans")}
        row.attrs["r"] = str(row_no)
    for col, cell in source.cells.items():
        have = row.cells.get(col)
        if cell.has_formula:
            if have is None or not have.has_content:
                copy = sheet.copied_formula_cell(cell, row_no, source.no)
                if have is not None and have.style:
                    copy.attrs["s"] = have.style
                row.cells[col] = copy
        elif have is None:
            attrs = {"r": f"{xlsx.col_letters(col)}{row_no}"}
            if cell.style:
                attrs["s"] = cell.style
            row.cells[col] = Cell(col, attrs, "")
