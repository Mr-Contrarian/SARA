"""Stage 4a7 section 1: plain list values from code, joined by the column's own rules."""
from types import SimpleNamespace

import pytest

from sara.modules.customer_reports import combine, filler, rows
from sara.modules.customer_reports.models import TemplateColumn, TemplateHeaderCell


def test_join_defaults_skip_blanks_and_remove_repeats():
    assert combine.render(["A", "", "B", "A"], None) == "A; B"
    assert combine.render(["A", "", "B", "A"], ", ", skip_blanks=False, remove_repeats=False) == "A, , B, A"
    assert combine.render(["A", "A"], " / ", remove_repeats=False) == "A / A"
    assert combine.render([], None) == ""


def test_plain_values_pass_through_with_their_type():
    assert combine.render("x", "; ") == "x"
    assert combine.render(3, "; ") == 3


def test_column_value_uses_the_columns_own_join():
    col = SimpleNamespace(source_key="technician_names", join_with=" / ", skip_blanks=True, remove_repeats=True, parts=None)
    assert filler.column_value(col, {"technician_names": ["Ann", "Bob", "Ann"]}) == "Ann / Bob"
    col.join_with = None
    assert filler.column_value(col, {"technician_names": ["Ann", "Bob"]}) == "Ann; Bob"


def test_location_path_column_join_with_is_the_level_separator():
    col = SimpleNamespace(source_key="location_path", join_with="/", skip_blanks=True, remove_repeats=True, parts=None,
                          path_include_site=False, path_site_separator="-", path_level_separator="-",
                          path_separator_2=None, path_separator_3=None, path_separator_4=None)
    row = {"_loc": ("Site", ("B1", "L2", "", ""))}
    assert filler.column_value(col, row) == "B1/L2"
    col.join_with = None
    assert filler.column_value(col, row) == "B1-L2"


def test_row_filter_matches_any_item_of_a_list():
    data = [{"w": ["W1", "W2"]}, {"w": []}, {"w": ["W3"]}, {"w": "W1"}]
    kept, dropped = rows.leave_out_rows(data, ("w", ["w2"]))
    assert kept == data[1:] and dropped == 1
    kept, dropped = rows.leave_out_rows(data, ("w", [rows.BLANK]))
    assert kept == [data[0], data[2], data[3]] and dropped == 1  # an empty list is blank


@pytest.mark.django_db
def test_join_rules_default_and_copy_on_the_models():
    from .helpers import make_template
    from sara.core.tests.helpers import make_contract
    tpl = make_template(client=make_contract().client, kind="asset_register")
    col = TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    cell = TemplateHeaderCell.objects.create(template=tpl, cell="B2", source_key="site_code")
    for o in (col, cell):
        assert o.join_with is None and o.skip_blanks is True and o.remove_repeats is True


def test_combined_location_path_part_takes_its_join_and_defaults():
    row = {"_loc": ("Site", ("B1", "L2", "", ""))}
    assert combine.part_text({"source": "location_path"}, row) == "Site / B1 / L2"
    assert combine.part_text({"source": "location_path", "join": " > "}, row) == "Site > B1 > L2"


def test_quote_list_sources_fill_with_the_columns_join():
    col = SimpleNamespace(source_key="quote_sor_code", join_with=None, skip_blanks=True, remove_repeats=True, parts=None)
    row = {"quote_sor_code": ["S1", "S2", "S1"]}
    assert filler.column_value(col, row) == "S1; S2"
    col.join_with = " + "
    assert filler.column_value(col, row) == "S1 + S2"
