"""Stage 4a5-1 sections 2.5 and 3: reading a numbers sheet and a completed workbook."""
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError

from sara.modules.completed_import import importer

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("text,expected", [
    ("6M", 6), ("6m", 6), ("3 months", 3), ("3 Monthly", 3), ("Annual", 12), ("yearly", 12), ("", None), ("x", None)])
def test_frequency_months(text, expected):
    assert importer.frequency_months(text, {"6m": 6}) == expected


@pytest.mark.parametrize("value,expected", [("NA", ""), ("n/a", ""), ("-", ""), (" ", ""), (" 123 ", "123"), (None, "")])
def test_number_text(value, expected):
    assert importer.number_text(value) == expected


def sheet(*rows, headings=("Ref", "Result")):
    return SimpleNamespace(
        headings=list(headings),
        rows=[SimpleNamespace(number=i + 2, cells=dict(zip(headings, r))) for i, r in enumerate(rows)])


def test_distinct_values_trim_and_case():
    s = sheet(("a", " Pass"), ("b", "pass "), ("c", "Fail"), ("d", ""))
    assert importer.distinct_values(s, "Result") == ["Pass", "Fail"]


def test_build_rows_refuses_without_initials_column():
    with pytest.raises(ValidationError) as err:
        importer.build_rows(sheet(("a", "Pass")), column_keys={"Result": "result"}, site_ref_heading="Ref",
                            value_map={"pass": "Pass"}, service_date="2027-01-01", default_initials="",
                            site_id=1, copy_asset_ids=set())
    assert importer.NO_INITIALS in err.value.messages
