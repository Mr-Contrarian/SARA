"""Stage 4a3 brief 9: every refusal message, and `Various` in header cells (10.17)."""
import io
import re
import zipfile
from datetime import date
from types import SimpleNamespace

import pytest

from sara.modules.customer_reports import api, package, rows
from sara.modules.customer_reports.errors import FillRefused
from sara.modules.customer_reports.models import TemplateFill

from .helpers import make_template
from .pkg_helpers import build_package


pytestmark = pytest.mark.django_db


def rewrite(data: bytes, edits: dict) -> bytes:
    """The same package with some parts passed through a function (the function gets and returns text)."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            blob = src.read(info.filename)
            if info.filename in edits:
                blob = edits[info.filename](blob.decode("utf-8")).encode("utf-8")
            dst.writestr(info.filename, blob)
    return out.getvalue()


def test_unknown_template_message():
    with pytest.raises(FillRefused) as exc:
        api.fill(0, {})
    assert str(exc.value) == "That template does not exist."
    assert not TemplateFill.objects.exists()


@pytest.mark.parametrize("kind, scope, message", [
    ("round_handover", {"round_id": 0}, "That round does not exist."),
    ("billing", {"round_id": 0}, "That round does not exist."),
    ("asset_register", {"site_id": 0}, "That site does not exist."),
    ("defects", {"site_id": 0}, "That site does not exist."),
])
def test_scope_that_does_not_exist_is_refused(kind, scope, message):
    tpl = make_template(kind=kind)
    with pytest.raises(FillRefused) as exc:
        api.fill(tpl.pk, scope)
    assert str(exc.value) == message
    assert not TemplateFill.objects.exists()


def test_package_without_sheets_is_refused():
    data = rewrite(build_package(), {"xl/workbook.xml": lambda t: re.sub(r"<sheet\b[^>]*/>", "", t)})
    with pytest.raises(FillRefused) as exc:
        package.fill_package(data, "Data", 5, {}, {})
    assert str(exc.value) == "The template has no sheets."


def test_sheet_without_data_section_is_refused():
    data = rewrite(build_package(), {"xl/worksheets/sheet2.xml": lambda t: re.sub(r"<sheetData\b.*?</sheetData>", "", t, flags=re.S)})
    with pytest.raises(FillRefused) as exc:
        package.fill_package(data, "Data", 5, {}, {"A": [("text", "x")]})
    assert str(exc.value) == "The template's sheet has no data section."


def test_below_message_wording():
    assert package.below_message(7) == "The template has content below row 7; move it or add rows to the template."


def header(row_list):
    site = SimpleNamespace(name="Demo Site", code="DEMO-S1")
    client = SimpleNamespace(name="Demo Client")
    return rows._header(row_list, site, None, "P1", client)


def test_header_various_when_rows_differ():
    out = header([
        {"contract_number": "C1", "_wos": ["W1"]},
        {"contract_number": "C2", "_wos": ["W2"]},
    ])
    assert out["contract_number"] == "Various" and out["work_orders"] == ["W1", "W2"]
    assert out["site_name"] == "Demo Site" and out["row_count"] == 2


def test_header_single_value_and_blank_rules():
    out = header([
        {"contract_number": "C1", "_wos": ["W1"]},
        {"contract_number": "C1", "_wos": ["W1"]},
        {"contract_number": "", "_wos": []},  # a blank does not count as different
    ])
    assert out["contract_number"] == "C1" and out["work_orders"] == ["W1"]
    blank = header([{"contract_number": "", "_wos": []}])
    assert blank["contract_number"] == "" and blank["work_orders"] == []  # all blank: left blank, never `Various`
    assert blank["report_date"] == date.today()
    assert rows._one_or_various([]) == ""
