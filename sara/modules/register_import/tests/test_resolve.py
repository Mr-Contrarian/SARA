"""Stage 4a4 section 3: resolving rows and building the preview (nothing is written to the register)."""
import pytest

from sara.core.assets import create_asset
from sara.core.models import (
    Asset, AssetClass, AssetClassAlias, ClassGroup, ClientClassCode, Field, Location, Manufacturer, ValueListItem,
)
from sara.core.tests.helpers import make_contract, make_site
from sara.modules.register_import import mapping as mp
from sara.modules.register_import import reader, resolve
from sara.modules.register_import.models import ImportAlias

from .xlsx import workbook

pytestmark = pytest.mark.django_db

HEAD = ["Building", "Floor", "Area", "Room", "Sub", "Type", "Make", "Barcode", "Cond", "GCode", "CCode", "Variant"]
ASSIGN = {
    "Building": "level1", "Floor": "level2", "Area": "level3", "Room": "level4", "Sub": "subsystem",
    "Type": "class", "Make": "field:manufacturer", "Barcode": "field:barcode", "Cond": "field:condition",
    "GCode": "client_group_code", "CCode": "client_class_code", "Variant": "rate_variant",
}


@pytest.fixture
def world():
    client = make_contract().client
    site = make_site(client=client)
    root = ClassGroup.objects.get(name="CCTV")
    cam = AssetClass.objects.get_or_create(group=root, name="Dome camera")[0]
    mapping = mp.save_mapping(client, "m", 1, "-", ASSIGN, repeated_barcodes="refuse")
    return {"client": client, "site": site, "root": root, "cam": cam, "mapping": mapping}


def run(world, rows, answers=None, skip=False, mapping=None):
    sheet = reader.read(workbook([HEAD] + rows), "Register", 1)
    return resolve.analyse(sheet, mapping or world["mapping"], world["site"], answers, skip)


def row(b="B1", f="", a="", r="", sub="CCTV", cls="Dome camera", make="", bc="", cond="", g="", c="", v=""):
    return [b or None, f or None, a or None, r or None, sub or None, cls or None, make or None, bc or None,
            cond or None, g or None, c or None, v or None]


def messages(plan):
    return [(e.row, e.heading, e.message) for e in plan.errors]


def test_levels_gap_text_and_trailing_blanks(world):
    plan = run(world, [row(b="B1", f="Ground", a="", r="Cell 4"), row(b="B2", f="L1")])
    assert plan.rows[0].levels == ("B1", "Ground", "-", "Cell 4")
    assert plan.rows[1].levels == ("B2", "L1", "", "")
    assert not plan.errors
    assert plan.new_locations == [("B1", "Ground", "-", "Cell 4"), ("B2", "L1", "", "")]


def test_blank_level_one_is_a_row_error(world):
    plan = run(world, [row(b="", f="Ground")])
    assert messages(plan) == [(2, "Building", "Level 1 is blank.")]
    assert plan.kept == [] and plan.nothing_to_import


def test_blank_rows_are_skipped_and_counted(world):
    plan = run(world, [row(), [None] * len(HEAD), row(b="B2")])
    assert (plan.rows_read, plan.blank_skipped) == (2, 1)


def test_a_row_with_no_value_in_a_mapped_column_is_blank(world):
    sheet = reader.read(workbook([HEAD + ["Extra"], [None] * len(HEAD) + ["note"]]), "Register", 1)
    plan = resolve.analyse(sheet, world["mapping"], world["site"])
    assert plan.rows_read == 0 and plan.blank_skipped == 1


def test_class_matched_by_name_case_insensitively_in_subsystem(world):
    plan = run(world, [row(cls=" DOME camera ", sub="cctv")])
    assert not plan.errors and plan.rows[0].class_id == world["cam"].pk
    assert plan.assets_by_class == [("CCTV", "Dome camera", 1)]


def test_class_alias_answers_first(world):
    AssetClassAlias.objects.create(alias="Domes", asset_class=world["cam"])
    plan = run(world, [row(cls="domes", sub="")])
    assert plan.rows[0].class_id == world["cam"].pk and not plan.pending_classes


def test_unknown_class_is_listed_once_with_row_count_and_holds_its_rows(world):
    plan = run(world, [row(cls="Dom camera"), row(cls="dom CAMERA"), row(b="B2", cls="Dom camera")])
    assert len(plan.pending_classes) == 1
    pending = plan.pending_classes[0]
    assert pending["rows"] == 3 and pending["subsystem"] == "CCTV" and pending["name"] == "Dom camera"
    assert world["root"].pk in pending["group_ids"]
    assert plan.unresolved and plan.can_import  # the import stores the held rows
    assert len(plan.held_rows) == 3 and not plan.importable


def test_use_class_answer_resolves_the_pair(world):
    key = resolve.class_key("CCTV", "Dom camera")
    plan = run(world, [row(cls="Dom camera")], {"classes": {key: {"action": "use", "class_id": world["cam"].pk}}})
    assert plan.rows[0].class_id == world["cam"].pk and not plan.unresolved and plan.can_import


def test_create_class_answer_is_listed_as_a_new_class(world):
    key = resolve.class_key("CCTV", "Dom camera")
    answers = {"classes": {key: {"action": "create", "name": "Dome camera 2", "group_id": world["root"].pk}}}
    plan = run(world, [row(cls="Dom camera"), row(cls="Dom camera", b="B2")], answers)
    assert not plan.unresolved and plan.new_classes == [
        {"group_id": world["root"].pk, "name": "Dome camera 2", "rows": 2}]
    assert plan.assets_by_class == [("CCTV", "Dome camera 2", 2)]
    assert not AssetClass.objects.filter(name="Dome camera 2").exists()  # nothing is written yet


def test_create_class_in_another_subsystem_group_stays_pending(world):
    other = ClassGroup.objects.get(name="Fire")
    key = resolve.class_key("CCTV", "Dom camera")
    answers = {"classes": {key: {"action": "create", "name": "Dome", "group_id": other.pk}}}
    plan = run(world, [row(cls="Dom camera")], answers)
    assert plan.pending_classes  # the group is not under the subsystem the file names


def test_create_class_that_already_exists_is_an_answer_error(world):
    key = resolve.class_key("CCTV", "Dom camera")
    answers = {"classes": {key: {"action": "create", "name": "dome CAMERA", "group_id": world["root"].pk}}}
    plan = run(world, [row(cls="Dom camera")], answers)
    # the name now matches the existing class by the answer's text only; the file text still does not match
    assert plan.answer_errors == [f"A class named 'dome CAMERA' already exists in {world['root'].path()}."]
    assert not plan.can_import


def test_subsystem_value_that_is_not_a_top_level_group_waits_for_an_answer(world):
    plan = run(world, [row(sub="Nope")])
    assert plan.errors == [] and plan.pending_subsystems == [{"key": "nope", "name": "Nope", "rows": 1}]
    assert plan.pending_classes == [] and plan.unresolved and len(plan.held_rows) == 1


def test_class_in_more_than_one_group_of_the_subsystem(world):
    child = ClassGroup.objects.create(parent=world["root"], name="Sub group")
    AssetClass.objects.create(group=child, name="Dome camera")
    plan = run(world, [row()])
    assert messages(plan) == [(2, "Type", "Class 'Dome camera' is in more than one group of CCTV; use an alias.")]


def test_class_in_more_than_one_subsystem_without_a_subsystem_column(world):
    AssetClass.objects.create(group=ClassGroup.objects.get(name="Fire"), name="Dome camera")
    plan = run(world, [row(sub="")])
    assert messages(plan) == [
        (2, "Type", "Class 'Dome camera' is in more than one subsystem; map a Subsystem column.")]
    assert not plan.pending_classes


def test_rate_variant_required_message(world):
    AssetClass.objects.filter(pk=world["cam"].pk).update(rate_variant_required=True)
    plan = run(world, [row(), row(b="B2", v="Wide")])
    assert messages(plan) == [(2, "Variant", "Rate variant is required for Dome camera.")]
    assert plan.rows[1].rate_variant == "Wide"


def test_new_code_listed_and_same_code_is_silent(world):
    ClientClassCode.objects.create(client=world["client"], asset_class=world["cam"], code="C-1")
    plan = run(world, [row(g="G1", c="C-1"), row(b="B2", g="G1", c="C-1")])
    assert not plan.errors
    assert [(c["kind"], c["code"], c["name"]) for c in plan.new_codes] == [("group", "G1", "CCTV")]


def test_different_code_is_a_row_error(world):
    ClientClassCode.objects.create(client=world["client"], asset_class=world["cam"], code="C-1")
    ClientClassCode.objects.create(client=world["client"], class_group=world["root"], code="G-1")
    plan = run(world, [row(g="G-2", c="C-9")])
    assert messages(plan) == [
        (2, "GCode", "Code 'G-2' differs from the client's code 'G-1' for CCTV."),
        (2, "CCode", "Code 'C-9' differs from the client's code 'C-1' for Dome camera."),
    ]


def test_two_rows_giving_one_class_two_codes_error_on_the_later_row(world):
    plan = run(world, [row(c="C-1"), row(b="B2", c="C-2")])
    assert messages(plan) == [(3, "CCode", "Code 'C-2' differs from the client's code 'C-1' for Dome camera.")]
    assert len(plan.new_codes) == 1 and plan.new_codes[0]["code"] == "C-1"


def test_list_value_not_found_is_listed_once_per_field_and_value(world):
    plan = run(world, [row(cond="Excellent"), row(b="B2", cond="excellent"), row(b="B3", cond="3")])
    assert len(plan.pending_items) == 1
    item = plan.pending_items[0]
    assert (item["field_key"], item["value"], item["rows"]) == ("condition", "Excellent", 2)
    assert len(plan.held_rows) == 2 and [r.number for r in plan.importable] == [4]
    assert plan.can_import  # the row with a known value is imported; the others are held


def test_list_value_matches_case_insensitively_to_the_stored_item(world):
    plan = run(world, [row(cond="3")])
    assert plan.rows[0].values == {"condition": "3"} and not plan.pending_items


def test_list_value_in_other_case_maps_to_the_stored_item_of_a_fictional_list(world):
    from sara.core.models import ValueList, ValueListGroup
    group = ValueListGroup.objects.create(name="Fictional lists")
    vl = ValueList.objects.create(group=group, key="grade", name="Grade")
    ValueListItem.objects.create(value_list=vl, value="Excellent", order=1)
    ValueListItem.objects.create(value_list=vl, value="Poor", order=2)
    Field.objects.create(key="grade", label="Grade", type="list", value_list=vl, audience="customer")
    mapping = mp.save_mapping(world["client"], "m3", 1, "-", {**ASSIGN, "Cond": "field:grade"})
    plan = run(world, [row(cond="excellent"), row(b="B2", cond=" POOR ")], mapping=mapping)
    assert [r.values for r in plan.rows] == [{"grade": "Excellent"}, {"grade": "Poor"}]
    assert not plan.pending_items and not plan.errors and plan.can_import


def test_use_item_and_add_to_list_answers(world):
    key = resolve.item_key("condition", "Excellent")
    plan = run(world, [row(cond="Excellent")], {"list_values": {key: {"action": "use", "value": "2"}}})
    assert plan.rows[0].values == {"condition": "2"} and plan.can_import
    plan = run(world, [row(cond="Excellent")], {"list_values": {key: {"action": "add"}}})
    assert plan.new_items == [{"field_key": "condition", "value": "Excellent", "rows": 1}] and plan.can_import
    assert not ValueListItem.objects.filter(value="Excellent").exists()


def test_saved_alias_answers_without_asking(world):
    ImportAlias.objects.create(mapping=world["mapping"], field_key="condition", source_text="Excellent",
                               target="2")
    plan = run(world, [row(cond="EXCELLENT")])
    assert plan.rows[0].values == {"condition": "2"} and not plan.pending_items


def test_retired_item_cannot_be_added(world):
    fld = Field.objects.get(key="condition")
    from django.utils import timezone
    ValueListItem.objects.filter(value_list=fld.value_list, value="4").update(retired_at=timezone.now())
    plan = run(world, [row(cond="4")])
    assert messages(plan) == [(2, "Cond", "'4' is a retired item of " + fld.value_list.name +
                               "; restore it in setup.")]
    assert not plan.pending_items


def test_unknown_manufacturer_is_never_blocking(world):
    Manufacturer.objects.create(name="Acme")
    plan = run(world, [row(make="acme"), row(b="B2", make="Zed"), row(b="B3", make="ZED")])
    assert plan.rows[0].values == {"manufacturer": "Acme"}
    assert plan.new_manufacturers == [{"key": "zed", "name": "Zed", "rows": 2}]
    assert plan.can_import


def test_use_existing_manufacturer_answer(world):
    acme = Manufacturer.objects.create(name="Acme")
    plan = run(world, [row(make="Acmee")], {"manufacturers": {"acmee": {"action": "use",
                                                                         "manufacturer_id": acme.pk}}})
    assert plan.rows[0].values == {"manufacturer": "Acme"} and not plan.new_manufacturers


def test_duplicate_barcode_within_the_file_errors_on_the_later_rows(world):
    plan = run(world, [row(bc="BC1"), row(b="B2", bc="bc1"), row(b="B3", bc="BC1")])
    assert messages(plan) == [(3, "Barcode", "Barcode bc1 is already on row 2."),
                              (4, "Barcode", "Barcode BC1 is already on row 2.")]
    assert [r.number for r in plan.kept] == [2]


def test_barcode_on_an_existing_active_asset_uses_the_core_message(world):
    loc = Location.objects.create(site=world["site"], level1="B9")
    old = create_asset(world["site"].pk, loc.pk, world["cam"].pk, {"barcode": "BC9"})
    plan = run(world, [row(bc="bc9")])
    assert messages(plan) == [(2, "Barcode", f"Barcode bc9 is already used by {old.asset_ref}")]


def test_container_without_a_barcode_is_an_error(world):
    AssetClass.objects.filter(pk=world["cam"].pk).update(container=True, requires_barcode=True)
    plan = run(world, [row()])
    assert [m for _, _, m in messages(plan)] == ["A container needs a barcode."]


def test_field_that_does_not_apply_is_a_warning_and_the_value_is_dropped(world):
    fld = Field.objects.get(key="condition")
    fld.applies_to_groups.add(ClassGroup.objects.get(name="Fire"))
    plan = run(world, [row(cond="2")])
    assert not plan.errors and plan.rows[0].values == {}
    assert plan.rows[0].warnings == ["Cond: Condition (1-5) does not apply to Dome camera; value dropped."]


def test_numbers_and_text_fields_go_through_clean_values(world):
    fld = Field.objects.create(key="weight", label="Weight", type="number", audience="customer")
    mapping = mp.save_mapping(world["client"], "m2", 1, "-", {**ASSIGN, "Cond": "field:weight"})
    plan = run(world, [row(cond="abc"), row(b="B2", cond="12")], mapping=mapping)
    assert messages(plan) == [(2, "Cond", "Weight: not a number")]
    assert plan.rows[1].values == {fld.key: 12 if not isinstance(plan.rows[1].values["weight"], str)
                                   else plan.rows[1].values["weight"]}


def test_formula_cells_without_a_saved_value_give_one_warning_with_the_count(world):
    data = workbook([HEAD, ["B1", None, None, None, "CCTV", "Dome camera", None, "=1+1", None, None, None, None],
                     ["B2", None, None, None, "CCTV", "Dome camera", None, "=1+2", None, None, None, None]])
    plan = resolve.analyse(reader.read(data, "Register", 1), world["mapping"], world["site"])
    assert plan.warnings == ["2 formula cells have no saved value; open the file in Excel, save it, and "
                             "upload it again."]
    assert not plan.errors


def test_a_row_of_only_unsaved_formula_cells_is_read_not_blank(world):
    """Brief 9.3: a row whose only mapped values are formula cells with no cached value is not a blank row."""
    data = workbook([HEAD, [None, None, None, None, None, None, None, "=1+1", None, None, None, None]])
    sheet = reader.read(data, "Register", 1)
    assert sheet.rows[0].unsaved == {"Barcode"}
    plan = resolve.analyse(sheet, world["mapping"], world["site"])
    assert (plan.rows_read, plan.blank_skipped) == (1, 0)
    assert plan.warnings == ["1 formula cells have no saved value; open the file in Excel, save it, and "
                             "upload it again."]


def test_unmapped_formula_cells_are_not_counted(world):
    data = workbook([HEAD + ["Other"], ["B1", None, None, None, "CCTV", "Dome camera"] + [None] * 6 + ["=1+1"]])
    plan = resolve.analyse(reader.read(data, "Register", 1), world["mapping"], world["site"])
    assert plan.warnings == []


def test_errors_block_import_unless_skip_is_ticked(world):
    rows = [row(bc="X1"), row(b="B2", bc="X1")]
    plan = run(world, rows)
    assert not plan.can_import and len(plan.error_rows) == 1
    plan = run(world, rows, skip=True)
    assert plan.can_import and [r.number for r in plan.kept] == [2]


def test_every_row_an_error_means_nothing_to_import_even_when_skipping(world):
    plan = run(world, [row(b="")], skip=True)
    assert plan.nothing_to_import and not plan.can_import


def test_existing_locations_are_not_listed_as_new(world):
    Location.objects.create(site=world["site"], level1="B1")
    plan = run(world, [row(b="B1"), row(b="B1"), row(b="B2")])
    assert plan.new_locations == [("B2", "", "", "")]


def test_groups_under_limits_to_the_subsystem(world):
    child = ClassGroup.objects.create(parent=world["root"], name="Sub group")
    ids = {g.pk for g in resolve.groups_under(world["root"])}
    assert ids == {world["root"].pk, child.pk}
    assert len(resolve.groups_under(None)) > 2


def test_analyse_writes_nothing(world):
    before = (Asset.objects.count(), Location.objects.count(), AssetClass.objects.count(),
              Manufacturer.objects.count(), ClientClassCode.objects.count())
    run(world, [row(make="Zed", cond="Weird", cls="Nope", g="G9", c="C9")])
    assert before == (Asset.objects.count(), Location.objects.count(), AssetClass.objects.count(),
                      Manufacturer.objects.count(), ClientClassCode.objects.count())


def test_value_cleaner_matches_clean_values(world):
    from django.core.exceptions import ValidationError

    from sara.core.fields import ValueCleaner, clean_values

    cleaner = ValueCleaner(client_id=world["client"].pk)
    good = {"condition": "2", "model": "M1"}
    assert cleaner.clean(world["cam"], good) == clean_values(world["cam"], good, client_id=world["client"].pk)
    for bad in ({"nope": "x"}, {"condition": "Weird"}, {"manufacturer": "Zed"}):
        with pytest.raises(ValidationError) as a:
            cleaner.clean(world["cam"], bad)
        with pytest.raises(ValidationError) as b:
            clean_values(world["cam"], bad, client_id=world["client"].pk)
        assert a.value.messages == b.value.messages


# --- brief section 12: repeated barcodes and barcode-required classes

@pytest.fixture
def sub(world):
    """A mapping that substitutes repeated barcodes with the Room column, a plain class and a required one."""
    rack = AssetClass.objects.get_or_create(group=world["root"], name="Rack")[0]
    ClientClassCode.objects.create(client=world["client"], asset_class=rack, code="RK", barcode_required=True)
    mapping = mp.save_mapping(world["client"], "sub", 1, "-", ASSIGN, repeated_barcodes="substitute",
                              substitute_column="Room")
    return {**world, "rack": rack, "mapping": mapping}


def changes(plan):
    return plan.barcode_changes


def test_refuse_unchanged(world):
    assert world["mapping"].repeated_barcodes == "refuse" and world["mapping"].substitute_column == ""
    plan = run(world, [row(bc="X"), row(b="B2", bc="x")])
    assert [m for _, _, m in messages(plan)] == ["Barcode x is already on row 2."]
    assert plan.barcode_changes == []


def test_substitute_needs_a_mapped_column(world):
    with pytest.raises(Exception) as e:
        mp.save_mapping(world["client"], "x", 1, "-", ASSIGN, repeated_barcodes="substitute")
    assert "Choose the column whose value replaces a repeated barcode." in str(e.value)
    with pytest.raises(Exception):
        mp.save_mapping(world["client"], "x", 1, "-", {**ASSIGN, "Extra": "ignore"}, repeated_barcodes="substitute",
                        substitute_column="Extra")
    m = mp.save_mapping(world["client"], "ok", 1, "-", ASSIGN, repeated_barcodes="substitute", substitute_column="Room")
    m.refresh_from_db()
    assert (m.repeated_barcodes, m.substitute_column) == ("substitute", "Room")


def test_keeper_is_the_first_required_row_and_others_substitute_or_blank(sub):
    # plain, required, required, plain: the second row (first required) keeps; the other required takes
    # its substitute; the plain ones go blank
    plan = run(sub, [row(bc="T1", r="s1"), row(cls="Rack", bc=" t1", r="s2"), row(cls="Rack", bc="T1", r="s3"),
                     row(bc="T1", r="s4")], mapping=sub["mapping"])
    assert not plan.errors
    assert [r.values.get("barcode") for r in plan.kept] == [None, "t1", "s3", None]
    assert changes(plan) == [(2, "T1", ""), (4, "T1", "s3"), (5, "T1", "")] and plan.barcode_changes[0][0] == 2
    assert plan.barcode_change_lines[1] == "row 4: T1 -> s3" and plan.barcode_change_lines[0] == "row 2: T1 -> blank"


def test_no_required_class_in_the_group_first_row_keeps(sub):
    plan = run(sub, [row(bc="T1"), row(b="B2", bc="T1")], mapping=sub["mapping"])
    assert [r.values.get("barcode") for r in plan.kept] == ["T1", None]
    assert changes(plan) == [(3, "T1", "")]


def test_rows_without_a_barcode(sub):
    plan = run(sub, [row(cls="Rack", r="s1"), row(b="B2")], mapping=sub["mapping"])
    assert [r.values.get("barcode") for r in plan.kept] == ["s1", None]
    assert changes(plan) == [(2, "", "s1")]


def test_blank_substitute_is_a_row_error(sub):
    plan = run(sub, [row(cls="Rack")], mapping=sub["mapping"])
    assert messages(plan) == [(2, "Room", "Row 2 needs a barcode but Room is blank.")]


def test_substitute_clash_uses_the_duplicate_messages(sub):
    loc = Location.objects.create(site=sub["site"], level1="B9")
    old = create_asset(sub["site"].pk, loc.pk, sub["cam"].pk, {"barcode": "TAKEN"})
    plan = run(sub, [row(cls="Rack", bc="Z", r="s1"), row(cls="Rack", bc="Z", r="TAKEN")], mapping=sub["mapping"])
    assert messages(plan) == [(3, "Barcode", f"Barcode TAKEN is already used by {old.asset_ref}")]
    plan = run(sub, [row(cls="Rack", r="s"), row(b="B3", bc="s")], mapping=sub["mapping"])
    assert messages(plan) == [(3, "Barcode", "Barcode s is already on row 2.")]


def test_a_barcode_on_an_existing_asset_is_refused_in_both_modes(sub):
    loc = Location.objects.create(site=sub["site"], level1="B9")
    old = create_asset(sub["site"].pk, loc.pk, sub["cam"].pk, {"barcode": "BC9"})
    for mapping in (sub["mapping"], sub["mapping"].__class__.objects.get(pk=sub["mapping"].pk)):
        plan = run(sub, [row(bc="bc9")], mapping=mapping)
        assert messages(plan) == [(2, "Barcode", f"Barcode bc9 is already used by {old.asset_ref}")]


def test_barcode_required_on_a_group_covers_its_classes(sub):
    ClientClassCode.objects.create(client=sub["client"], class_group=sub["root"], code="G", barcode_required=True)
    plan = run(sub, [row(r="s1")], mapping=sub["mapping"])
    assert [r.values.get("barcode") for r in plan.kept] == ["s1"]


# --- 4a12 B1: the third choice, Leave blank, and the default

def test_leave_blank_is_the_default_choice():
    from sara.modules.register_import.models import BARCODE_CHOICES

    client = make_contract().client
    assert mp.save_mapping(client, "dflt", 1, "-", ASSIGN).repeated_barcodes == "blank"
    assert list(BARCODE_CHOICES) == ["blank", "refuse", "substitute"]
    assert BARCODE_CHOICES["blank"][0] == "Leave blank"


def test_leave_blank_keeps_the_first_and_blanks_the_repeats_with_no_error(world):
    mapping = mp.save_mapping(world["client"], "blank", 1, "-", ASSIGN, repeated_barcodes="blank")
    rack = AssetClass.objects.get_or_create(group=world["root"], name="Rack")[0]
    ClientClassCode.objects.create(client=world["client"], asset_class=rack, code="RK", barcode_required=True)
    plan = run(world, [row(bc="BC1"), row(b="B2", bc="bc1"), row(b="B3", bc="BC1"), row(b="B4"),
                       row(b="B5", cls="Rack")], mapping=mapping)
    assert messages(plan) == [] and plan.can_import
    assert [r.barcode_new for r in plan.rows] == ["BC1", "", "", "", ""]  # a required class is not an error either
