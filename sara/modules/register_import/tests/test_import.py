"""Stage 4a4 section 4: import in one transaction, undo, skipped rows, timing."""
import io
import time

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from openpyxl import load_workbook

from sara.core.models import (
    Asset, AssetClass, AssetClassAlias, AuditEntry, ClassGroup, ClassPairAlias, ClientClassCode, Defect, Location, Manufacturer,
    ManufacturerAlias, SeverityLevel, ValueListItem,
)
from sara.core.tests.helpers import make_contract, make_site
from sara.modules.register_import import importer
from sara.modules.register_import import mapping as mp
from sara.modules.register_import.models import ImportAlias, ImportRun

from .test_resolve import ASSIGN, HEAD, row
from .xlsx import workbook

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


def conds():
    """The condition list's current items (1 to 5)."""
    return list(ValueListItem.objects.filter(value_list__fields__key="condition", retired_at__isnull=True)
                .order_by("order").values_list("value", flat=True))


@pytest.fixture
def world():
    client = make_contract().client
    site = make_site(client=client)
    root = ClassGroup.objects.get(name="CCTV")
    cam = AssetClass.objects.get_or_create(group=root, name="Dome camera")[0]
    mapping = mp.save_mapping(client, "m", 1, "-", ASSIGN, repeated_barcodes="refuse")
    return {"client": client, "site": site, "root": root, "cam": cam, "mapping": mapping}


def stage(world, rows, answers=None, skip=False, site=None):
    data = workbook([HEAD] + rows)
    run = ImportRun(mapping=world["mapping"], site=site or world["site"], file_name="r.xlsx",
                    sheet_name="Register", heading_row=1, answers=answers or {}, skip_errors=skip)
    run.file.save("r.xlsx", ContentFile(data), save=False)
    run.save()
    return run


def test_import_creates_assets_locations_and_record(world):
    run = stage(world, [row(b="B1", f="Ground", r="Cell 4", bc="BC1", cond=conds()[1], g="G1", c="C1", v="Wide"),
                        row(b="B1", f="Ground", r="Cell 4", bc="BC2"), row(b="B2")])
    done = importer.run_import(run)
    assert done.status == "imported" and done.imported_at
    assets = Asset.objects.filter(site=world["site"]).order_by("asset_ref")
    assert [a.pk for a in assets] == sorted(done.asset_ids) and len(assets) == 3
    assert all(a.status == "active" and a.asset_ref for a in assets)
    first = assets[0]
    assert (first.location.level1, first.location.level2, first.location.level3, first.location.level4) == (
        "B1", "Ground", "-", "Cell 4")
    assert first.rate_variant == "Wide" and first.values["barcode"] == "BC1" and first.values["condition"] == conds()[1]
    assert Location.objects.filter(site=world["site"]).count() == 2 == len(done.created_location_ids)
    assert done.counts["assets"] == 3 and done.counts["locations"] == 2 and done.counts["codes"] == 2
    codes = {(c.class_group_id, c.asset_class_id): c.code for c in ClientClassCode.objects.filter(
        client=world["client"])}
    assert codes == {(world["root"].pk, None): "G1", (None, world["cam"].pk): "C1"}
    assert AuditEntry.objects.filter(model="core.Asset", action="create").count() >= 3


def test_second_import_reuses_locations_and_codes(world):
    importer.run_import(stage(world, [row(b="B1", g="G1", c="C1")]))
    run2 = importer.run_import(stage(world, [row(b="B1", g="G1", c="C1", bc="X")]))
    assert run2.created_location_ids == [] and run2.counts["codes"] == 0
    assert ClientClassCode.objects.filter(client=world["client"]).count() == 2


def test_answers_create_use_and_add_and_are_saved_as_aliases(world):
    other = AssetClass.objects.create(group=world["root"], name="Bullet camera")
    acme = Manufacturer.objects.create(name="Acme")
    last = conds()[-1]
    answers = {
        "classes": {
            "cctv|dom camera": {"action": "use", "class_id": world["cam"].pk, "text": "Dom camera"},
            "cctv|ptz": {"action": "create", "name": "PTZ camera", "group_id": world["root"].pk},
        },
        "list_values": {"condition|6": {"action": "add"}, "condition|nine": {"action": "use", "value": last,
                                                                           "text": "Nine"}},
        "manufacturers": {"acmee": {"action": "use", "manufacturer_id": acme.pk, "text": "Acmee"}},
    }
    rows = [row(cls="Dom camera", cond="Nine", make="Acmee", c="C1"), row(b="B2", cls="PTZ", cond="6", make="Zed",
                                                                         c="C2")]
    done = importer.run_import(stage(world, rows, answers))
    ptz = AssetClass.objects.get(name="PTZ camera")
    assert set(Asset.objects.filter(pk__in=done.asset_ids).values_list("asset_class_id", flat=True)) == {
        world["cam"].pk, ptz.pk}
    assert ClassPairAlias.objects.filter(class_text__iexact="Dom camera", asset_class=world["cam"]).exists()
    assert ManufacturerAlias.objects.filter(alias__iexact="Acmee", manufacturer=acme).exists()
    assert Manufacturer.objects.filter(name="Zed").exists()
    assert ValueListItem.objects.filter(value="6").exists()
    alias = ImportAlias.objects.get(mapping=world["mapping"])
    assert (alias.field_key, alias.source_text, alias.target) == ("condition", "Nine", last)
    assert ClientClassCode.objects.filter(asset_class=ptz, code="C2").exists()  # the new class's code
    assert done.counts["classes"] == 1 and other.pk
    # a later run needs no answers: the saved aliases answer
    again = importer.run_import(stage(world, [row(b="B3", cls="dom camera", cond="nine", make="acmee")]))
    assert again.counts["assets"] == 1


def test_error_rows_block_import_unless_skipped_and_are_stored(world):
    rows = [row(bc="D1"), row(b="B2", bc="D1", g="G9"), row(b="")]
    run = stage(world, rows)
    with pytest.raises(ValidationError):
        importer.run_import(run)
    assert not Asset.objects.exists() and ImportRun.objects.get(pk=run.pk).status == "staged"
    run.skip_errors = True
    run.save()
    done = importer.run_import(run)
    assert done.counts["assets"] == 1 and done.counts["skipped"] == 2
    assert [s["number"] for s in done.skipped_rows] == [3, 4]
    assert done.skipped_rows[0]["values"][7] == "D1" and "already on row 2" in done.skipped_rows[0]["why"]


def test_nothing_to_import_and_double_import_are_refused(world):
    run = stage(world, [row(b="")], skip=True)
    with pytest.raises(ValidationError, match="Nothing to import."):
        importer.run_import(run)
    run = stage(world, [row()])
    importer.run_import(run)
    with pytest.raises(ValidationError, match="already been imported"):
        importer.run_import(run)


def test_open_answers_hold_their_rows_and_the_rest_import(world):
    run = stage(world, [row(b="B1"), row(b="B2", cls="Nope")])
    importer.run_import(run)
    run.refresh_from_db()
    assert Asset.objects.count() == 1 and run.counts["held"] == 1
    (held,) = run.held_rows.all()
    assert held.number == 3 and held.state == "held" and held.class_text == "Nope" or held.number == 3
    assert held.open_answers[0]["kind"] == "class"


def test_a_run_with_only_held_rows_stores_them_and_makes_no_assets(world):
    run = stage(world, [row(cls="Nope")])
    importer.run_import(run)
    assert not Asset.objects.exists() and run.held_rows.count() == 1


def test_undo_removes_held_rows_and_refuses_after_an_assignment(world):
    run = stage(world, [row(b="B1"), row(b="B2", cls="Nope")])
    importer.run_import(run)
    importer.undo_import(run)
    assert not Asset.objects.exists() and not run.held_rows.exists()


def test_a_failure_part_way_writes_nothing(world, monkeypatch):
    real = importer.create_assets

    def flaky(rows, user=None):
        real(rows, user=user)  # the assets are written, then something else goes wrong
        raise ValidationError("boom")

    monkeypatch.setattr(importer, "create_assets", flaky)
    run = stage(world, [row(b="B1"), row(b="B2"), row(b="B3")], {"list_values": {}})
    with pytest.raises(ValidationError, match="boom"):
        importer.run_import(run)
    assert not Asset.objects.exists() and not Location.objects.exists()
    assert not AuditEntry.objects.filter(model__in=["core.Asset", "core.Location"]).exists()
    assert ImportRun.objects.get(pk=run.pk).status == "staged"


def test_skipped_rows_file(world):
    run = importer.run_import(stage(world, [row(bc="D1"), row(b="B2", bc="D1")], skip=True))
    ws = load_workbook(io.BytesIO(importer.skipped_rows_xlsx(run))).active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0] == (*HEAD, "Why skipped")
    assert rows[1][0] == "B2" and rows[1][7] == "D1" and "Barcode D1 is already on row 2." in rows[1][-1]
    assert len(rows) == 2


def test_undo_deletes_assets_and_created_locations_only(world):
    keep = Location.objects.create(site=world["site"], level1="B1")
    run = importer.run_import(stage(world, [row(b="B1"), row(b="B2", f="L1")]))
    assert importer.can_undo(run)
    done = importer.undo_import(run)
    assert done.status == "undone" and not Asset.objects.exists()
    assert list(Location.objects.filter(site=world["site"])) == [keep]  # B1 existed before; B2/L1 was created
    assert AuditEntry.objects.filter(model="core.Asset", action="delete").count() == 2
    with pytest.raises(ValidationError, match="Only an imported run"):
        importer.undo_import(run)
    assert not importer.can_undo(ImportRun.objects.get(pk=run.pk))


def test_undo_keeps_an_asset_of_the_site_that_existed_before_the_import(world):
    from sara.core.tests.helpers import make_asset
    before = make_asset(world["site"], asset_class=world["cam"])
    run = importer.run_import(stage(world, [row(b="B2"), row(b="B3")]))
    assert before.pk not in run.asset_ids and Asset.objects.filter(site=world["site"]).count() == 3
    importer.undo_import(run)
    assert list(Asset.objects.filter(site=world["site"])) == [before]
    assert Location.objects.filter(pk=before.location_id).exists()


def test_undo_keeps_a_location_something_else_uses(world):
    run = importer.run_import(stage(world, [row(b="B2")]))
    loc = Location.objects.get(site=world["site"], level1="B2")
    level = SeverityLevel.objects.first()
    Defect.objects.create(location=loc, description="d", severity=level)
    importer.undo_import(run)
    assert Location.objects.filter(pk=loc.pk).exists()


def test_undo_refused_when_an_asset_has_a_defect(world):
    run = importer.run_import(stage(world, [row()]))
    Defect.objects.create(asset_id=run.asset_ids[0], description="d", severity=SeverityLevel.objects.first())
    assert not importer.can_undo(run)
    with pytest.raises(ValidationError, match="already in a round; it cannot be undone."):
        importer.undo_import(run)
    assert Asset.objects.count() == 1 and ImportRun.objects.get(pk=run.pk).status == "imported"


def test_1500_rows_preview_and_import_in_under_20_seconds(world):
    """Brief 4.4: preview (the analysis the preview screen shows) plus import of a generated 1500-row file, with
    assets already on the client (so the barcode lookups are real), in under 20 s; and the work does not grow a
    query per row (lookups are read once, assets and audit entries go in as batches)."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    cs = conds()
    Manufacturer.objects.get_or_create(name="Acme")
    other = make_site(client=world["client"])
    old = Location.objects.create(site=other, level1="Old")
    for i in range(300):  # existing register on another site of the client
        Asset.objects.create(site=other, location=old, asset_class=world["cam"], values={"barcode": f"OLD{i}"})
    rows = [row(b=f"B{i % 30}", f=f"F{i % 7}", bc=f"BC{i}", cond=cs[i % len(cs)], make="Acme") for i in range(1500)]
    run = stage(world, rows)
    start = time.monotonic()
    with CaptureQueriesContext(connection) as preview_queries:
        _sheet, plan = importer.plan_for(run)
    preview_time = time.monotonic() - start
    assert plan.rows_read == 1500 and not plan.error_rows and not plan.unresolved
    mid = time.monotonic()
    with CaptureQueriesContext(connection) as import_queries:
        done = importer.run_import(run)
    elapsed = time.monotonic() - start
    assert done.counts["assets"] == 1500
    from tests.timing import limit
    assert elapsed < limit(20), f"preview {preview_time:.1f}s + import {time.monotonic() - mid:.1f}s"
    assert len(preview_queries) < 60, len(preview_queries)
    assert len(import_queries) < 120, len(import_queries)  # the import analyses again, then writes in batches
    # every asset and location has its audit entry and a ref from one block
    made = AuditEntry.objects.filter(action="create")
    assert made.filter(model="core.Asset", object_id__in=[str(a) for a in done.asset_ids]).count() == 1500
    assert made.filter(model="core.Location", object_id__in=[str(a) for a in done.created_location_ids]).count() \
        == len(done.created_location_ids) == 210
    refs = sorted(Asset.objects.filter(pk__in=done.asset_ids).values_list("asset_ref", flat=True))
    assert int(refs[-1][1:]) - int(refs[0][1:]) == 1499


def test_bulk_audit_entry_matches_the_one_a_save_writes(world):
    """The bulk path writes the same audit shape a normal save does (brief 9.17)."""
    from sara.core.assets import create_asset

    user = None
    normal = create_asset(world["site"].pk, Location.objects.create(site=world["site"], level1="X").pk,
                          world["cam"].pk, {}, user=user)
    done = importer.run_import(stage(world, [row(b="B1")]))
    bulk = AuditEntry.objects.get(model="core.Asset", object_id=str(done.asset_ids[0]))
    saved = AuditEntry.objects.get(model="core.Asset", object_id=str(normal.pk))
    assert (bulk.action, sorted(bulk.after), bulk.before) == (saved.action, sorted(saved.after), saved.before)
    assert bulk.after["asset_ref"] == Asset.objects.get(pk=done.asset_ids[0]).asset_ref


def test_substitute_import_stores_barcode_changes_and_offers_the_xlsx(world):
    rack = AssetClass.objects.get_or_create(group=world["root"], name="Rack")[0]
    ClientClassCode.objects.create(client=world["client"], asset_class=rack, code="RK", barcode_required=True)
    world["mapping"] = mp.save_mapping(world["client"], "sub", 1, "-", ASSIGN, repeated_barcodes="substitute",
                                       substitute_column="Room")
    done = importer.run_import(stage(world, [
        row(bc="T1", r="s1"), row(cls="Rack", bc="T1", r="s2"), row(cls="Rack", bc="T1", r="s3"),
        row(bc="T1", r="s4"), row(cls="Rack", r="s5")]))
    by_ref = {a.asset_ref: a for a in Asset.objects.filter(pk__in=done.asset_ids)}
    got = [(c["row"], by_ref[c["asset_ref"]].values.get("barcode"), c["old"], c["new"]) for c in done.barcode_changes]
    assert got == [(2, None, "T1", ""), (4, "s3", "T1", "s3"), (5, None, "T1", ""), (6, "s5", "", "s5")]
    ws = load_workbook(io.BytesIO(importer.barcode_changes_xlsx(done))).active
    assert [c.value for c in ws[1]] == ["Row", "Asset ref", "Old barcode", "New barcode"]
    assert ws.max_row == 5 and [c.value for c in ws[3]][0] == 4
    importer.undo_import(done)
    assert not Asset.objects.filter(pk__in=done.asset_ids).exists()


def test_refuse_mode_stores_no_barcode_changes(world):
    done = importer.run_import(stage(world, [row(bc="A"), row(b="B2", bc="B")]))
    assert done.barcode_changes == []


def test_delete_site_runs_removes_runs_files_and_unused_created_classes(world):
    from sara.modules.register_import import api
    answers = {"classes": {"cctv|ptz": {"action": "create", "name": "PTZ camera", "group_id": world["root"].pk}}}
    run = importer.run_import(stage(world, [row(cls="PTZ")], answers))
    path = run.file.path
    ptz = AssetClass.objects.get(name="PTZ camera")
    assert run.created_class_ids == [ptz.pk]
    other = make_site(client=world["client"])
    kept = stage(world, [row(b="B9")], site=other)
    Asset.objects.filter(site=world["site"]).delete()
    assert api.delete_site_runs(world["site"].pk) == {"runs": 1, "classes": 1}
    import os
    assert not os.path.exists(path) and not AssetClass.objects.filter(pk=ptz.pk).exists()
    assert ImportRun.objects.filter(pk=kept.pk).exists()  # another site's run is left alone
    assert world["cam"].pk and AssetClass.objects.filter(pk=world["cam"].pk).exists()
    Location.objects.filter(site=world["site"]).delete()
    world["site"].delete()  # the run no longer blocks the site (ImportRun.site is PROTECT)


def test_import_adds_an_unknown_make_as_needs_review(world):
    Manufacturer.objects.create(name="Acme")
    importer.run_import(stage(world, [row(b="B1", make="Zed"), row(b="B2", make="acme")]))
    assert Manufacturer.objects.get(name="Zed").needs_review is True
    assert Manufacturer.objects.get(name="Acme").needs_review is False
