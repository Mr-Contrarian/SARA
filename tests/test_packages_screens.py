"""Setup > Packages screens: export download, import preview, choices, permissions (stage 4d brief 2, items 1 and 2)."""
import io
import zipfile

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from sara.core.models import Frequency

pytestmark = pytest.mark.django_db


def login(role):
    user = get_user_model().objects.create_user(f"u_{role.lower()}")
    user.groups.add(Group.objects.get(name=role))
    client = Client()
    client.force_login(user)
    return client


def export_bytes(client, **sections):
    data = {"name": "My defs", "description": "d", **{f"s_{k}": "on" for k in sections}}
    return client.post("/packages/export/", data)


def test_only_an_admin_reaches_the_screens():
    for role in ("Coordinator", "Viewer"):
        c = login(role)
        assert c.get("/packages/export/").status_code == 403
        assert c.get("/packages/import/").status_code == 403
    assert Client().get("/packages/export/").status_code == 302


def test_export_page_lists_every_section_ticked():
    page = login("Admin").get("/packages/export/").content.decode()
    for key in ("class_tree", "fields", "frequencies", "task_list_presets", "labour_roles"):
        assert f'name="s_{key}"' in page
    assert page.count(" checked") >= 10


def test_export_downloads_a_sarapack_with_dependencies_added():
    resp = export_bytes(login("Admin"), task_list_presets=1)
    assert resp.status_code == 200 and resp["Content-Disposition"].endswith('my-defs.sarapack"')
    names = zipfile.ZipFile(io.BytesIO(resp.content)).namelist()
    assert "sections/class_tree.json" in names and "sections/frequencies.json" in names


def test_export_needs_a_section_and_a_name():
    c = login("Admin")
    assert b"Tick at least one section" in c.post("/packages/export/", {"name": "x"}).content
    assert b"Give the package a name" in c.post("/packages/export/", {"s_frequencies": "on"}).content


def upload(client, blob, name="x.sarapack"):
    return client.post("/packages/import/", {"action": "upload", "file": SimpleUploadedFile(name, blob)})


def test_import_rejects_a_file_that_is_not_a_package():
    resp = upload(login("Admin"), b"not a zip")
    assert resp.status_code == 200 and b"errorlist" in resp.content


def test_import_preview_choice_and_apply():
    c = login("Admin")
    blob = export_bytes(c, frequencies=1).content
    freq = Frequency.objects.first()
    months = freq.months
    freq.months = months + 50
    freq.save()
    resp = upload(c, blob)
    assert resp.status_code == 302
    page = c.get(resp["Location"]).content.decode()
    assert "1 clash" in page and "Keep mine" in page and freq.code in page
    # default: keep mine
    token_url = resp["Location"]
    done = c.post(token_url, {"action": "import", "s_0": "on"})
    assert done.status_code == 200 and b"Package imported" in done.content or b"Kept mine" in done.content
    freq.refresh_from_db()
    assert freq.months == months + 50
    # a fresh upload, choose the file's row
    resp = upload(c, blob)
    url = resp["Location"]
    page = c.get(url).content.decode()
    name = next(line for line in page.split('"') if line.startswith("c_0_"))
    c.post(url, {"action": "import", "s_0": "on", name: "file"})
    freq.refresh_from_db()
    assert freq.months == months


def test_use_the_files_for_every_clash_and_unticked_section_skipped():
    c = login("Admin")
    blob = export_bytes(c, frequencies=1).content
    Frequency.objects.update(months=99)
    url = upload(c, blob)["Location"]
    c.post(url, {"action": "import"})  # section not ticked: nothing applied
    assert set(Frequency.objects.values_list("months", flat=True)) == {99}
    url = upload(c, blob)["Location"]
    c.post(url, {"action": "import", "s_0": "on", "all_0": "file"})
    assert 99 not in set(Frequency.objects.values_list("months", flat=True))


def test_a_failing_import_shows_the_row_and_keeps_the_file_waiting():
    c = login("Admin")
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(export_bytes(c, frequencies=1).content)) as src, \
            zipfile.ZipFile(buf, "w") as out:
        for n in src.namelist():
            data = src.read(n)
            if n == "sections/frequencies.json":
                data = b'[{"code": "ZZ7", "months": "many"}]'
            out.writestr(n, data)
    url = upload(c, buf.getvalue())["Location"]
    resp = c.post(url, {"action": "import", "s_0": "on"})
    assert b"ZZ7" in resp.content and not Frequency.objects.filter(code="ZZ7").exists()


def test_a_dead_token_goes_back_to_upload():
    resp = login("Admin").get("/packages/import/?t=" + "0" * 32)
    assert b'name="file"' in resp.content
