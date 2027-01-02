"""Stage 4a4 section 5: the import screens (rights, the step flow, stale runs, downloads)."""
import datetime
import io

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from openpyxl import load_workbook

from sara.core.models import Asset, AssetClass, ClassGroup
from sara.core.tests.helpers import make_contract, make_site
from sara.modules.register_import import importer
from sara.modules.register_import import mapping as mp
from sara.modules.register_import.models import ImportRun

from .test_resolve import ASSIGN, HEAD, row
from .xlsx import workbook

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


def user_in(role):
    u = get_user_model().objects.create_user(role.lower())
    u.groups.add(Group.objects.get(name=role))
    return u


@pytest.fixture
def world():
    client = make_contract().client
    site = make_site(client=client)
    root = ClassGroup.objects.get(name="CCTV")
    cam = AssetClass.objects.get_or_create(group=root, name="Dome camera")[0]
    return {"client": client, "site": site, "root": root, "cam": cam}


def staged(world, rows, mapping=None, **kw):
    run = ImportRun(site=world["site"], file_name="r.xlsx", sheet_name="Register", heading_row=1,
                    mapping=mapping, **kw)
    run.file.save("r.xlsx", ContentFile(workbook([HEAD] + rows)), save=False)
    run.save()
    return run


def test_every_screen_needs_the_change_right(client, world):
    run = staged(world, [row()])
    urls = ("/register-import/", "/register-import/new/", f"/register-import/{run.pk}/map/",
            f"/register-import/{run.pk}/resolve/", f"/register-import/{run.pk}/preview/", f"/register-import/{run.pk}/")
    client.force_login(user_in("Viewer"))
    assert [client.get(u).status_code for u in urls] == [403] * len(urls)
    client.force_login(user_in("Coordinator"))
    assert all(client.get(u).status_code in (200, 302) for u in urls)


def test_upload_rejects_a_bad_file_and_creates_a_staged_run(client, world):
    client.force_login(user_in("Coordinator"))
    bad = client.post("/register-import/new/", {"site": world["site"].pk, "file": SimpleUploadedFile("a.csv", b"x")})
    assert bad.status_code == 200 and b"errorlist" in bad.content and ImportRun.objects.count() == 0
    nosite = client.post("/register-import/new/", {"file": SimpleUploadedFile("a.xlsx", workbook([HEAD]))})
    assert b"Choose the site." in nosite.content
    ok = client.post("/register-import/new/", {
        "site": world["site"].pk, "file": SimpleUploadedFile("r.xlsx", workbook([HEAD, row()]))})
    run = ImportRun.objects.get()
    assert ok.status_code == 302 and ok["Location"] == f"/register-import/{run.pk}/map/"
    assert run.status == "staged" and run.sheet_name == "Register" and run.user.username == "coordinator"


def test_xlsm_fixture_uploads_to_a_staged_run(client, world):
    from pathlib import Path

    path = Path(__file__).resolve().parents[4] / "tests" / "fixtures" / "register_import.xlsm"
    client.force_login(user_in("Coordinator"))
    resp = client.post("/register-import/new/", {
        "site": world["site"].pk, "file": SimpleUploadedFile(path.name, path.read_bytes())})
    run = ImportRun.objects.get()
    assert resp.status_code == 302 and resp["Location"] == f"/register-import/{run.pk}/map/"
    assert run.status == "staged" and run.file_name.endswith(".xlsm") and run.sheet_name == "Site Register"


def test_map_picks_the_clients_saved_mapping_and_saves_a_new_one(client, world):
    client.force_login(user_in("Coordinator"))
    saved = mp.save_mapping(world["client"], "m", 1, "-", ASSIGN)
    run = staged(world, [row()])
    page = client.get(f"/register-import/{run.pk}/map/").content.decode()
    assert "Building" in page and f'<option value="{saved.pk}" selected>' in page
    other = staged(world, [row()])
    posted = {"action": "save", "sheet": "Register", "heading_row": 1, "n": len(HEAD), "name": "fresh",
              "gap_text": "-", "repeated_barcodes": "refuse", "substitute_column": ""}
    for i, h in enumerate(HEAD):
        posted[f"heading-{i}"], posted[f"target-{i}"] = h, ASSIGN[h]
    resp = client.post(f"/register-import/{other.pk}/map/", {**posted, "mapping": "new"})
    other.refresh_from_db()
    assert resp.status_code == 302 and other.mapping.name == "fresh"
    # a mapping without Class is refused with the message and nothing is saved
    posted["name"] = "bad"
    posted["target-5"] = "ignore"
    bad = client.post(f"/register-import/{staged(world, [row()]).pk}/map/", {**posted, "mapping": "new"})
    assert b"Map a column to Level 1 and one to Class." in bad.content


def test_resolve_use_class_and_rights(client, world):
    mapping = mp.save_mapping(world["client"], "m", 1, "-", ASSIGN)
    run = staged(world, [row(cls="Dome cam")], mapping=mapping)
    url = f"/register-import/{run.pk}/resolve/"
    client.force_login(user_in("Coordinator"))
    page = client.get(url).content.decode()
    assert "Use class" in page and "Create class" not in page
    key = "cctv|dome cam"
    refused = client.post(url, {"n_classes": 1, "c0_key": key, "c0_text": "Dome cam", "c0_action": "create",
                                "c0_name": "Dome cam", "c0_group": world["root"].pk})
    assert refused.status_code == 200 and b"You do not have the right to create classes" in refused.content
    done = client.post(url, {"n_classes": 1, "c0_key": key, "c0_text": "Dome cam", "c0_action": "use",
                             "c0_class": world["cam"].pk})
    run.refresh_from_db()
    assert done.status_code == 302 and run.answers["classes"][key]["class_id"] == world["cam"].pk
    assert "Dome cam" in client.get(url).content.decode()  # shown under Answers given
    client.force_login(user_in("Admin"))
    fresh = staged(world, [row(cls="Dome cam")], mapping=mapping)
    assert "Create class" in client.get(f"/register-import/{fresh.pk}/resolve/").content.decode()


def test_coordinator_cannot_add_a_list_item_and_gets_the_no_add_item_message(client, world):
    """Brief 9.10: the `add` answer needs core.add_valuelistitem; a Coordinator has no such right."""
    mapping = mp.save_mapping(world["client"], "m", 1, "-", ASSIGN)
    run = staged(world, [row(cond="Excellent")], mapping=mapping)
    url = f"/register-import/{run.pk}/resolve/"
    key = "condition|excellent"
    post = {"n_items": 1, "i0_key": key, "i0_text": "Excellent", "i0_action": "add"}
    client.force_login(user_in("Coordinator"))
    refused = client.post(url, post)
    assert refused.status_code == 200
    assert b"You do not have the right to add list items; use an existing item." in refused.content
    run.refresh_from_db()
    assert not (run.answers or {}).get("list_values")
    # an Admin may add: the same post is accepted and stored
    client.force_login(user_in("Admin"))
    done = client.post(url, post)
    run.refresh_from_db()
    assert done.status_code == 302 and run.answers["list_values"][key]["action"] == "add"


def test_preview_import_result_and_undo(client, world):
    mapping = mp.save_mapping(world["client"], "m", 1, "-", ASSIGN)
    run = staged(world, [row(b="B1", bc="BC1"), row(b="", bc="BC2")], mapping=mapping)
    client.force_login(user_in("Coordinator"))
    url = f"/register-import/{run.pk}/preview/"
    page = client.get(url).content.decode()
    assert "Assets to create: 1" in page and "Rows with errors: 1" in page and "Level 1 is blank." in page
    blocked = client.post(url, {"action": "import"})
    assert b"Rows with errors block the import" in blocked.content and Asset.objects.count() == 0
    done = client.post(url, {"action": "import", "skip_errors": "on"})
    assert done.status_code == 302 and done["Location"] == f"/register-import/{run.pk}/"
    run.refresh_from_db()
    assert run.status == "imported" and Asset.objects.filter(site=world["site"]).count() == 1
    result = client.get(f"/register-import/{run.pk}/").content.decode()
    assert "Assets created: 1" in result and "Download skipped rows" in result and "Undo import" in result
    skipped = client.get(f"/register-import/{run.pk}/skipped.xlsx")
    assert skipped["Content-Type"].endswith("sheet")
    assert load_workbook(__import__("io").BytesIO(skipped.content)).active.cell(1, 13).value == "Why skipped"
    # a staged page redirects to the result, and only POST undoes
    assert client.get(f"/register-import/{run.pk}/undo/").status_code == 405
    client.post(f"/register-import/{run.pk}/undo/")
    run.refresh_from_db()
    assert run.status == "undone" and Asset.objects.count() == 0
    assert client.get(f"/register-import/{run.pk}/map/")["Location"] == f"/register-import/{run.pk}/"


def test_stale_runs_are_flagged_and_only_stale_runs_can_be_deleted(client, world):
    client.force_login(user_in("Coordinator"))
    run = staged(world, [row()])
    assert client.post(f"/register-import/{run.pk}/delete/").status_code == 302
    assert ImportRun.objects.filter(pk=run.pk).exists()  # fresh run: refused
    ImportRun.objects.filter(pk=run.pk).update(created_at=timezone.now() - datetime.timedelta(days=8))
    assert b"Stale" in client.get("/register-import/").content
    assert b"more than 7 days" in client.get(f"/register-import/{run.pk}/").content
    name = ImportRun.objects.get(pk=run.pk).file.name
    storage = ImportRun.objects.get(pk=run.pk).file.storage
    client.post(f"/register-import/{run.pk}/delete/")
    assert not ImportRun.objects.filter(pk=run.pk).exists() and not storage.exists(name)


def test_barcode_changes_download(client, world):
    mapping = mp.save_mapping(world["client"], "m", 1, "-", ASSIGN)
    run = staged(world, [row(bc="BC1")], mapping=mapping)
    client.force_login(user_in("Coordinator"))
    assert client.get(f"/register-import/{run.pk}/barcode-changes.xlsx").status_code == 404  # staged
    importer.run_import(run)
    resp = client.get(f"/register-import/{run.pk}/barcode-changes.xlsx")
    assert resp.status_code == 200
    assert [c.value for c in load_workbook(__import__("io").BytesIO(resp.content)).active[1]] == [
        "Row", "Asset ref", "Old barcode", "New barcode"]


def test_map_step_keeps_the_sheet_list_on_a_bad_heading_row(client, world):
    """Stage 4a5-1c: a repeated heading on the chosen sheet still lists every sheet; the other sheet reads."""
    import re

    data = workbook([["Ref", "Ref", "Count"]], sheet="Totals", title_rows=2)
    wb = load_workbook(io.BytesIO(data))
    site = wb.create_sheet("Site")
    for r in ([], [], ["Barcode", "Description"], ["B1", "x"]):
        site.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    run = ImportRun(site=world["site"], file_name="r.xlsx", sheet_name="Totals", heading_row=3)
    run.file.save("r.xlsx", ContentFile(buf.getvalue()), save=False)
    run.save()
    client.force_login(user_in("Coordinator"))
    html = client.get(f"/register-import/{run.pk}/map/", {"sheet": "Totals", "heading_row": 3}).content.decode()
    block = re.search(r'<select name="sheet">(.*?)</select>', html, re.S).group(1)
    assert "appears twice" in html and re.findall(r"<option[^>]*>([^<]*)</option>", block) == ["Totals", "Site"]
    html = client.get(f"/register-import/{run.pk}/map/", {"sheet": "Site", "heading_row": 3}).content.decode()
    assert "appears twice" not in html and "Barcode" in html


# --- 4a12 C1, C4, C5: funnel markup the script uses, Import with the tick only, enabled Import with row errors

def _mapped(world):
    return mp.save_mapping(world["client"], "m", 1, "-", ASSIGN)


def test_resolve_rows_carry_the_funnel_hooks_and_nothing_is_hidden_by_the_server(client, world):
    run = staged(world, [row(b="B1", bc="B1", sub="Newsys", cls="Newcls", make="Senstrar"),
                         row(b="B2", bc="B2", make="Senstar")], mapping=_mapped(world))
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/resolve/").content.decode()
    for table in ("resolve-subsystems", "resolve-makes"):
        assert f'id="{table}"' in page
    assert 'data-funnel-action' in page and 'data-show-for="use"' in page and "import_funnel.js" in page
    form = page[page.index("<form method=\"post\">"):page.index("</form>")]
    assert "data-alias-box" in page and " hidden" not in form  # no script: every input shows


def test_resolve_class_row_has_use_and_create_parts(client, world):
    run = staged(world, [row(b="B1", bc="B1", cls="Dome cam")], mapping=_mapped(world))
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/resolve/").content.decode()
    assert 'id="resolve-classes"' in page and 'data-show-for="use"' in page  # Coordinator may not create classes


def test_preview_import_is_enabled_with_row_errors_and_names_the_rows(client, world):
    run = staged(world, [row(b="B1", bc="BC1"), row(b="", bc="BC2")], mapping=_mapped(world))
    client.force_login(user_in("Coordinator"))
    url = f"/register-import/{run.pk}/preview/"
    page = client.get(url).content.decode()
    assert 'value="import" class="btn btn-primary">Import' in page  # enabled: no `disabled`
    blocked = client.post(url, {"action": "import"}).content.decode()
    assert "Rows with errors block the import: row " in blocked and Asset.objects.count() == 0


def test_preview_import_with_the_tick_box_only_imports(client, world):
    """No Update preview first: the tick box posted with Import is honoured and saved."""
    run = staged(world, [row(b="B1", bc="BC1"), row(b="", bc="BC2")], mapping=_mapped(world))
    client.force_login(user_in("Coordinator"))
    done = client.post(f"/register-import/{run.pk}/preview/", {"action": "import", "skip_errors": "on"})
    run.refresh_from_db()
    assert done.status_code == 302 and run.skip_errors and Asset.objects.count() == 1


def test_preview_import_is_disabled_only_when_there_is_nothing_to_import(client, world):
    run = staged(world, [], mapping=_mapped(world))
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/preview/").content.decode()
    assert "Nothing to import" in page and 'class="btn btn-primary" disabled>Import' in page
