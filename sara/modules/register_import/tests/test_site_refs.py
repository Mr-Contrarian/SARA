"""Stage 4a5-1 section 1.4: site refs in the register import and the counter after it."""
import pytest
from django.core.files.base import ContentFile

from sara.core.models import AssetClass, ClassGroup, Field
from sara.core.tests.helpers import make_contract, make_site
from sara.modules.register_import import importer, reader, resolve
from sara.modules.register_import import mapping as mp
from sara.modules.register_import.models import ImportRun

from .xlsx import workbook

pytestmark = pytest.mark.django_db

HEAD = ["Building", "Type", "Ref"]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


@pytest.fixture
def world():
    Field.objects.create(key="site_ref", label="Site asset ref", type="text", role="site_ref", audience="customer")
    client = make_contract().client
    site = make_site(client=client)
    site.ref_prefix = "DS"
    site.save()
    AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="CCTV"), name="Dome camera")
    mapping = mp.save_mapping(client, "m", 1, "-", {"Building": "level1", "Type": "class", "Ref": "field:site_ref"})
    return {"site": site, "mapping": mapping}


def stage(world, rows):
    run = ImportRun(mapping=world["mapping"], site=world["site"], file_name="r.xlsx", sheet_name="Register",
                    heading_row=1, answers={}, skip_errors=False)
    run.file.save("r.xlsx", ContentFile(workbook([HEAD] + rows)), save=False)
    run.save()
    return run


def test_refs_are_kept_and_counter_moves_past_the_highest(world):
    run = importer.run_import(stage(world, [["B1", "Dome camera", "DS1"], ["B1", "Dome camera", "ds12"],
                                            ["B1", "Dome camera", "OLD-5"], ["B1", "Dome camera", None]]))
    from sara.core.models import Asset

    refs = sorted(a.values.get("site_ref", "") for a in Asset.objects.filter(site=world["site"]))
    assert refs == ["", "DS1", "OLD-5", "ds12"]
    world["site"].refresh_from_db()
    assert world["site"].next_ref_number == 13


def test_counter_never_goes_down_and_undo_keeps_it(world):
    Site = type(world["site"])
    Site.objects.filter(pk=world["site"].pk).update(next_ref_number=50)
    run = importer.run_import(stage(world, [["B1", "Dome camera", "DS3"]]))
    world["site"].refresh_from_db()
    assert world["site"].next_ref_number == 50
    Site.objects.filter(pk=world["site"].pk).update(next_ref_number=2)
    run = importer.run_import(stage(world, [["B1", "Dome camera", "DS9"]]))
    world["site"].refresh_from_db()
    assert world["site"].next_ref_number == 10
    importer.undo_import(run)
    world["site"].refresh_from_db()
    assert world["site"].next_ref_number == 10


def test_duplicate_in_file_and_already_on_site_are_row_errors(world):
    importer.run_import(stage(world, [["B1", "Dome camera", "DS1"]]))
    sheet = reader.read(workbook([HEAD, ["B1", "Dome camera", "DS7"], ["B2", "Dome camera", "ds7"],
                                  ["B3", "Dome camera", "DS1"]]), "Register", 1)
    plan = resolve.analyse(sheet, world["mapping"], world["site"])
    msgs = [(e.row, e.message) for e in plan.errors]
    assert (3, "Site asset ref ds7 is already on row 2.") in msgs
    assert any(r == 4 and m.startswith("Site asset ref DS1 is already on A") for r, m in msgs)
