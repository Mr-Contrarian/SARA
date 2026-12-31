"""Stage 4a4 section 2: reading the workbook and choosing / saving the mapping."""
import datetime

import pytest
from django.core.exceptions import ValidationError

from sara.core.tests.helpers import make_contract
from sara.modules.register_import import mapping as mp
from sara.modules.register_import import reader
from sara.modules.register_import.models import ImportColumn, ImportMapping

from .xlsx import workbook

pytestmark = pytest.mark.django_db


def test_reads_headings_rows_and_title_rows():
    data = workbook([["Building", "Class", "Qty"], ["B1", "Camera", 3], [None, None, None], ["B2", "Door", 4.0]],
                    title_rows=2)
    sheet = reader.read(data, "Register", 3)
    assert sheet.headings == ["Building", "Class", "Qty"]
    assert [r.number for r in sheet.rows] == [4, 5, 6]
    assert sheet.rows[0].cells == {"Building": "B1", "Class": "Camera", "Qty": "3"}
    assert sheet.rows[2].cells["Qty"] == "4"  # no trailing .0 (9.15)


def test_trailing_empty_rows_are_dropped_and_inner_ones_kept():
    sheet = reader.read(workbook([["A"], ["x"], [None], [None]]), "Register", 1)
    assert [r.number for r in sheet.rows] == [2]
    sheet = reader.read(workbook([["A"], [None], ["x"]]), "Register", 1)
    assert [r.number for r in sheet.rows] == [2, 3]


def test_text_conversion():
    assert reader.text(" a ") == "a"
    assert reader.text("   ") is None
    assert reader.text(5.0) == "5" and reader.text(5.5) == "5.5" and reader.text(7) == "7"
    assert reader.text(datetime.datetime(2026, 3, 4)) == "2026-03-04"
    assert reader.text(datetime.date(2026, 3, 4)) == "2026-03-04"
    assert reader.text(True) == "yes"


def test_repeated_heading_and_empty_heading_row_are_refused():
    with pytest.raises(ValidationError, match="appears twice"):
        reader.read(workbook([["A", "A"], [1, 2]]), "Register", 1)
    with pytest.raises(ValidationError, match="no headings"):
        reader.read(workbook([["A"], [1]]), "Register", 5)


def test_unknown_sheet_and_bad_file():
    with pytest.raises(ValidationError, match="no sheet"):
        reader.read(workbook([["A"]]), "Nope", 1)
    with pytest.raises(ValidationError, match="Upload an .xlsx or .xlsm"):
        reader.sheet_names(b"not a workbook")
    with pytest.raises(ValidationError):
        reader.check_name("register.csv")
    reader.check_name("Register.XLSM")


def test_sheet_names_lists_every_sheet():
    assert reader.sheet_names(workbook([["A"]], extra_sheets=["Other"])) == ["Register", "Other"]


def test_more_than_5000_rows_is_refused_and_5000_is_fine():
    ok = workbook([["A"]] + [[i] for i in range(5000)])
    assert len(reader.read(ok, "Register", 1).rows) == 5000
    with pytest.raises(ValidationError, match="The sheet has more than 5000 rows; split it."):
        reader.read(workbook([["A"]] + [[i] for i in range(5001)]), "Register", 1)


def test_formula_without_saved_value_is_flagged():
    sheet = reader.read(workbook([["A", "B"], ["x", "=1+1"], [None, "=2+2"]]), "Register", 1)
    assert sheet.rows[0].unsaved == {"B"} and sheet.rows[0].cells["B"] is None
    assert sheet.rows[1].unsaved == {"B"}  # a row whose only values are such cells is not dropped (9.3)


def test_samples_are_three_distinct_values():
    sheet = reader.read(workbook([["A"], ["x"], ["x"], ["y"], [None], ["z"], ["w"]]), "Register", 1)
    assert reader.samples(sheet, "A") == ["x", "y", "z"]


@pytest.fixture
def client():
    return make_contract().client


def _save(client, name="Sheet", **assign):
    base = {"Building": "level1", "Type": "class", "Misc": "ignore"}
    base.update(assign)
    return mp.save_mapping(client, name, 2, "-", base)


def test_save_mapping_creates_columns(client):
    m = _save(client)
    assert m.heading_row == 2 and m.gap_text == "-"
    assert {c.heading: c.target for c in m.columns.all()} == {"Building": "level1", "Type": "class", "Misc": "ignore"}


def test_save_mapping_needs_level1_and_class_and_writes_nothing(client):
    with pytest.raises(ValidationError) as e:
        mp.save_mapping(client, "x", 1, "-", {"A": "level1", "B": "ignore"})
    assert "Map a column to Level 1 and one to Class." in e.value.messages
    assert not ImportMapping.objects.exists()


def test_save_mapping_refuses_a_target_mapped_twice_and_bad_targets(client):
    with pytest.raises(ValidationError) as e:
        mp.save_mapping(client, "x", 1, "-", {"A": "level1", "B": "level1", "C": "class", "D": "field:nope"})
    assert any("mapped to both" in m for m in e.value.messages)
    assert any("not an active field" in m for m in e.value.messages)


def test_fields_may_repeat_and_rate_variant_is_a_target(client):
    m = mp.save_mapping(client, "x", 1, "-", {
        "A": "level1", "B": "class", "C": "field:model", "D": "field:serial", "E": "rate_variant"})
    assert m.columns.count() == 5


def test_save_mapping_name_unique_per_client_and_update_in_place(client):
    m = _save(client, "Sheet")
    with pytest.raises(ValidationError, match="already has a mapping"):
        _save(client, "sheet")
    m2 = mp.save_mapping(client, "Sheet", 4, "n/a", {"Building": "level1", "Type": "class"}, mapping=m)
    assert m2.pk == m.pk and m2.heading_row == 4 and m2.gap_text == "n/a" and m2.columns.count() == 2


def test_find_mapping_needs_every_mapped_heading_by_text(client):
    m = _save(client)
    assert mp.find_mapping(client, ["Building", "Type", "Extra"]) == m
    assert mp.find_mapping(client, ["Building"]) is None  # Type missing
    assert mp.find_mapping(client, ["Type", "Building"]) == m  # column order does not matter
    other = make_contract().client
    assert mp.find_mapping(other, ["Building", "Type"]) is None


def test_ignored_headings_are_not_required(client):
    m = _save(client)
    assert mp.find_mapping(client, ["Building", "Type"]) == m  # Misc is ignored, so not needed


def test_default_assignments_and_target_choices(client):
    m = _save(client)
    assert mp.default_assignments(["Building", "New"], m) == {"Building": "level1", "New": "ignore"}
    assert mp.default_assignments(["x"]) == {"x": "ignore"}
    targets = [t for t, _ in mp.target_choices()]
    assert "level1" in targets and "rate_variant" in targets and "field:model" in targets and targets[-1] != ""


def test_heading_cell_with_spaces_reads_trimmed_and_the_saved_mapping_is_still_picked(client):
    sheet = reader.read(workbook([[" Building ", "Type  ", "Misc"], ["B1", "Camera", "x"]]), "Register", 1)
    assert sheet.headings == ["Building", "Type", "Misc"]
    m = _save(client)
    assert mp.find_mapping(client, sheet.headings) == m


def test_find_mapping_matches_headings_exactly_so_a_case_difference_finds_none(client):
    """Headings keep their case (brief 1.2): 'building' is not the saved 'Building'. Pins the current rule."""
    m = _save(client)
    assert mp.find_mapping(client, ["Building", "Type"]) == m
    assert mp.find_mapping(client, ["building", "Type"]) is None
    assert mp.find_mapping(client, ["BUILDING", "TYPE"]) is None


def test_save_mapping_with_an_empty_gap_text_stores_a_dash(client):
    m = mp.save_mapping(client, "gap", 1, "", {"Building": "level1", "Type": "class"})
    m.refresh_from_db()
    assert m.gap_text == "-"
    m2 = mp.save_mapping(client, "gap2", 1, None, {"Building": "level1", "Type": "class"})
    m2.refresh_from_db()
    assert m2.gap_text == "-"
