"""Read-only helpers on an .xlsx package (zipfile + ElementTree): sheet names and their parts."""
from __future__ import annotations

import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"

COL_RE = re.compile(r"^[A-Z]{1,3}$")
CELL_RE = re.compile(r"^([A-Z]{1,3})([1-9][0-9]{0,6})$")
MAX_COL = 16384
MAX_ROW = 1048576


def col_number(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def col_letters(number: int) -> str:
    out = ""
    while number:
        number, rem = divmod(number - 1, 26)
        out = chr(65 + rem) + out
    return out


def valid_column(letters: str) -> bool:
    return bool(COL_RE.match(letters or "")) and col_number(letters) <= MAX_COL


def valid_cell(ref: str) -> bool:
    m = CELL_RE.match(ref or "")
    return bool(m) and col_number(m.group(1)) <= MAX_COL and int(m.group(2)) <= MAX_ROW


def split_cell(ref: str) -> tuple[str, int]:
    m = CELL_RE.match(ref)
    return m.group(1), int(m.group(2))


class NotAWorkbook(ValueError):
    pass


def open_package(data: bytes) -> zipfile.ZipFile:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = set(zf.namelist())
    except zipfile.BadZipFile as exc:
        raise NotAWorkbook(str(exc)) from exc
    if "xl/workbook.xml" not in names or "[Content_Types].xml" not in names:
        raise NotAWorkbook("not a workbook")
    return zf


def is_macro(zf: zipfile.ZipFile) -> bool:
    types = zf.read("[Content_Types].xml").decode("utf-8", "replace")
    return "macroEnabled" in types or "xl/vbaProject.bin" in zf.namelist()


def sheet_parts(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    """[(sheet name, part path)] in workbook order."""
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels.iter(f"{{{PKG_REL}}}Relationship")}
    out = []
    for sheet in wb.iter(f"{{{NS}}}sheet"):
        rel = target.get(sheet.get(f"{{{REL}}}id"), "")
        path = rel.lstrip("/") if rel.startswith("/") else posixpath.normpath(posixpath.join("xl", rel))
        out.append((sheet.get("name"), path))
    return out


def sheet_names(data: bytes) -> list[str]:
    return [name for name, _ in sheet_parts(open_package(data))]
