"""Stage 4a5-2 section 4: defect category through the copy, the import, the review, the defect and the report source
(fictional data)."""
import io

import pytest
from django.core.management import call_command
from django.test import override_settings
from openpyxl import load_workbook

from sara.core.models import Defect, ValueList, ValueListGroup, ValueListItem
from sara.core.tests.helpers import contract_for
from sara.modules.returns import api as returns_api
from sara.modules.returns.models import ReturnException
from sara.modules.returns.tests.test_api import FAIL_ROW, SHEET, W

pytestmark = pytest.mark.django_db
CATEGORIES = ["Equipment Reliability", "Statutory Compliance", "Safety Related"]
LABEL = "Defect category"


@pytest.fixture
def plain(tmp_path):
    """The demo contract with no category list."""
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield None


def _give_list(site_code="DEMO-S1"):
    from sara.core.models import Site

    contract = contract_for(Site.objects.get(code=site_code))
    group = ValueListGroup.objects.create(name="Defects")
    vl = ValueList.objects.create(group=group, key="defect_categories", name="Defect categories")
    for i, v in enumerate(CATEGORIES, start=1):
        ValueListItem.objects.create(value_list=vl, value=v, order=i)
    contract.defect_category_list = vl
    contract.save()
    return contract


@pytest.fixture
def w(plain):
    _give_list()
    yield W()


def _headers(data):
    ws = load_workbook(io.BytesIO(data))[SHEET]
    return [c.value for c in ws[1] if c.value]


def test_no_list_no_column_no_list_sheet_entry(plain):
    w0 = W()
    keys = _headers(w0.data)
    assert "defect_category" not in keys
    wb = load_workbook(io.BytesIO(w0.data))
    assert "SARA_DefectCategories" not in wb.defined_names


def test_list_adds_a_column_after_severity_with_list_validation(w):
    keys = _headers(w.data)
    assert keys.index("defect_category") == keys.index("defect_severity") + 1
    wb = load_workbook(io.BytesIO(w.data))
    ws = wb[SHEET]
    col = keys.index("defect_category") + 1  # row 1 starts with the hidden asset_ref and checksum keys
    assert ws.cell(row=2, column=col).value == LABEL
    letter = ws.cell(row=2, column=col).column_letter
    dvs = [dv for dv in ws.data_validations.dataValidation if str(dv.sqref).startswith(letter)]
    assert dvs and dvs[0].type == "list" and dvs[0].formula1 == "SARA_DefectCategories"
    lists = wb["Lists"]
    name = wb.defined_names["SARA_DefectCategories"].attr_text
    assert CATEGORIES[0] in [c.value for r in lists.iter_rows() for c in r] and "Lists!" in name


def test_valid_category_is_stored_on_the_defect_and_shown_in_the_panel_and_report(w):
    w.stage([(w.refs[0], {**FAIL_ROW, "defect_labour": "1 hour", "defect_category": "safety related"})])
    assert not [k for k, _m in w.kinds() if k == "bad_value"]
    panel = returns_api.review(w.ret)
    assert panel["defects"][0]["category"] == "Safety Related"  # the list's own spelling
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    defect = Defect.objects.get(asset__asset_ref=w.refs[0])
    assert defect.category == "Safety Related"


def test_blank_category_is_allowed(w):
    w.stage([(w.refs[0], {**FAIL_ROW, "defect_labour": "1 hour"})])
    assert not [k for k, _m in w.kinds() if k == "bad_value"]
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    assert Defect.objects.get(asset__asset_ref=w.refs[0]).category == ""


def test_category_off_the_list_is_bad_value_and_the_fix_form_offers_the_list(w):
    w.stage([(w.refs[0], {**FAIL_ROW, "defect_labour": "1 hour", "defect_category": "Weather"})])
    assert ("bad_value", f"{LABEL}: 'Weather' is not a valid {LABEL}.") in w.kinds()
    exc = ReturnException.objects.get(return_ref_id=w.ret, kind="bad_value")
    inputs = returns_api.fix_inputs(w.ret)[exc.pk]
    assert inputs == [{"key": "defect_category", "label": LABEL, "select": CATEGORIES}]
    row = exc.row
    assert returns_api.correct_row(row.pk, {"defect_category": "Statutory Compliance"}, w.user) == 1
    assert not [k for k, _m in w.kinds() if k == "bad_value"]


def test_contract_without_a_list_keeps_no_category(plain):
    w0 = W()
    w0.stage([(w0.refs[0], {**FAIL_ROW, "defect_labour": "1 hour"})])
    assert not [k for k, _m in w0.kinds() if k == "bad_value"]
    w0.resolve_all()
    returns_api.approve(w0.ret, w0.user)
    assert Defect.objects.get(asset__asset_ref=w0.refs[0]).category == ""


def test_defect_admin_shows_the_category():
    from sara.core.admin import DefectAdmin

    assert "category" in DefectAdmin.list_display
    assert any("category" in opts["fields"] for _n, opts in DefectAdmin.fieldsets)

