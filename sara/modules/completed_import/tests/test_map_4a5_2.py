"""Stage 4a5-2 section 3: the completed workbook map screen - grouped targets, pre-picked columns, the site asset
ref mapped like any column, ignored columns hidden."""
from types import SimpleNamespace

import pytest

from sara.modules.completed_import import importer, views

from .test_importer_4a5_1 import sheet, world  # noqa: F401

pytestmark = pytest.mark.django_db


def test_targets_are_grouped_round_results_first_then_register_details(world):  # noqa: F811
    groups = dict(views._targets())
    assert list(groups) == [views.ROUND_GROUP, views.REGISTER_GROUP]
    results = [k for k, _ in groups[views.ROUND_GROUP]]
    assert results[:3] == ["result", "tech_initials", "date_serviced"]
    assert "defect_description" in results and "tech_notes" in results
    register = [k for k, _ in groups[views.REGISTER_GROUP]]
    assert world.key in register and "level1" in register and "result" not in register
    assert sorted(results + register) == sorted(set(results + register))  # nothing offered twice


def test_a_heading_equal_to_a_label_or_key_is_picked_once(world):  # noqa: F811
    picks = views._prepick(["Result", "  tech initials ", "Site asset ref", "date_serviced", "Result", "Whatever"])
    assert picks == {"Result": "result", "  tech initials ": "tech_initials", "Site asset ref": world.key,
                     "date_serviced": "date_serviced"}  # the second Result stays Ignore


def test_the_site_ref_is_the_heading_mapped_to_the_site_ref_field(world):  # noqa: F811
    s = sheet(("Where", "Done", "By"), (world.assets[0].values[world.key], "Y", "DT1"))
    cols = {"Where": world.key, "Done": "result", "By": "tech_initials"}
    rows, summary = importer.build_rows(
        s, column_keys=cols, site_ref_heading="", value_map={"y": "Pass"}, service_date="2027-03-10",
        default_initials="", site_id=world.site.pk, copy_asset_ids=world.copy_ids)
    assert summary["matched"] == 1 and rows[0]["ref"] == world.assets[0].asset_ref
    assert world.key not in rows[0]["cells"]  # a matched row carries no register change for the ref itself


def test_no_column_mapped_to_the_site_ref_is_refused_by_name(world):  # noqa: F811
    s = sheet(("Done", "By"), ("Y", "DT1"))
    with pytest.raises(importer.ValidationError) as err:
        importer.build_rows(
            s, column_keys={"Done": "result", "By": "tech_initials"}, site_ref_heading="", value_map={"y": "Pass"},
            service_date="2027-03-10", default_initials="", site_id=world.site.pk, copy_asset_ids=world.copy_ids)
    assert "Map one column to Site asset ref" in err.value.messages[0]


def test_an_unmatched_row_keeps_the_ref_on_the_new_asset(world):  # noqa: F811
    s = sheet(("Where", "Done", "By"), ("NOPE-1", "Y", "DT1"))
    rows, summary = importer.build_rows(
        s, column_keys={"Where": world.key, "Done": "result", "By": "tech_initials"}, site_ref_heading="",
        value_map={"y": "Pass"}, service_date="2027-03-10", default_initials="", site_id=world.site.pk,
        copy_asset_ids=world.copy_ids)
    assert summary["new"] == 1 and rows[0]["cells"][world.key] == "NOPE-1"


def test_screen_prepicks_hides_ignored_and_shows_them_on_request(world, client):  # noqa: F811
    from django.contrib.auth.models import Group
    from django.core.files.uploadedfile import SimpleUploadedFile

    from sara.modules.register_import.tests.xlsx import workbook
    world.user.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(world.user)
    rid = world.copy_id and views.rounds_api.copy_info(world.copy_id)["round_id"]
    base = f"/completed-import/round/{rid}/completed/"
    data = workbook([["Site asset ref", "Result", "Mystery"], [world.assets[0].values[world.key], "Y", "x"]])
    resp = client.post(base, {"action": "upload", "file": SimpleUploadedFile("d.xlsx", data)})
    page = client.get(resp["Location"])
    html = page.content.decode()
    assert page.status_code == 200 and "Show 1 ignored column" in html and html.index("<details>") < html.index("Mystery")
    assert "Site asset ref" in html and "<optgroup" in html and 'name="site_ref_heading"' not in html
    shown = client.post(resp["Location"], {"form": "map", "hide_posted": "1", "action": "reload", "sheet": "Register",
                                           "heading_row": "1"})
    body = shown.content.decode()
    assert "Mystery" in body and "<details>" not in body  # the box was left unticked: nothing folded


def test_a_saved_mapping_keeps_its_site_ref_through_the_migration(world):  # noqa: F811
    import importlib

    from sara.modules.completed_import.models import CompletedColumn, CompletedMapping
    migration = importlib.import_module("sara.modules.completed_import.migrations.0002_site_ref_is_a_mapped_column")
    m = CompletedMapping.objects.create(client=world.site.client, name="old", heading_row=1)
    CompletedColumn.objects.create(mapping=m, heading="Done", target="result")
    migration.attach(CompletedColumn, world.key, [(m.pk, "Ref")])
    migration.attach(CompletedColumn, world.key, [(m.pk, "Other")])  # it already has one: left alone
    assert dict(CompletedColumn.objects.filter(mapping=m).values_list("heading", "target")) == {
        "Done": "result", "Ref": world.key}
    assert views._saved_mapping(world.site.client_id, ["Ref", "Done"]) == m
