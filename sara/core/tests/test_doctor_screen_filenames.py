"""Stage 4a6: Windows-safe names, the storage, the doctor and the Backups screen."""
import os
from datetime import datetime, timedelta, timezone

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from sara.core import backup, doctor
from sara.core.filenames import safe_name


@pytest.mark.parametrize("raw,expected", [
    ("a<b>c:d\"e/f\\g|h?i*j.xlsx", "a_b_c_d_e_f_g_h_i_j.xlsx"),
    ("report. ", "report"),
    ("CON", "_CON"), ("con.txt", "_con.txt"), ("LPT1.xlsx", "_LPT1.xlsx"), ("CONSOLE.txt", "CONSOLE.txt"),
    ("", "file"), ("...", "file"), ("tab\tname.txt", "tab_name.txt"),
])
def test_safe_name(raw, expected):
    assert safe_name(raw) == expected


def test_safe_name_is_bounded_and_keeps_the_extension():
    name = safe_name("x" * 400 + ".xlsx")
    assert len(name) <= 150 and name.endswith(".xlsx")


def test_storage_never_writes_a_name_windows_rejects(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    saved = default_storage.save('returns/Site: A*B?/CON.xlsx', ContentFile(b"x"))
    assert not set('<>:"|?*') & set(saved)
    assert (tmp_path / saved).read_bytes() == b"x"
    assert "CON" not in saved.split("/")[-1].split(".")[0] or saved.split("/")[-1].startswith("_")


def test_doctor_checks_with_fakes(settings, tmp_path):
    assert doctor.check_python((3, 11, 0))[0] is False and doctor.check_python((3, 12, 1))[0] is True
    settings.SARA_BACKUP_DIR = tmp_path / "b"
    assert doctor.check_newest_backup()[0] is False  # none yet
    (tmp_path / "b").mkdir()
    f = tmp_path / "b" / "SARA-backup-x-20300101-1200.sarabackup"
    f.write_bytes(b"x")
    now = datetime.now(timezone.utc)
    assert doctor.check_newest_backup(now)[0] is True
    assert doctor.check_newest_backup(now + timedelta(days=3))[0] is False
    assert "3 days old" in doctor.check_newest_backup(now + timedelta(days=3))[1]
    assert doctor.check_disk(lambda p: type("U", (), {"free": 10 * 1024 ** 2})())[0] is False
    assert doctor.check_disk(lambda p: type("U", (), {"free": 50 * 1024 ** 3})())[0] is True
    settings.MEDIA_ROOT = tmp_path / "m"
    assert doctor.check_media()[0] is True
    os.chmod(tmp_path / "m", 0o500)
    try:
        if os.geteuid() != 0:
            assert doctor.check_media()[0] is False
    finally:
        os.chmod(tmp_path / "m", 0o700)


def test_schedule_check_is_windows_only():
    assert doctor.check_schedule("linux") is None
    ok = doctor.check_schedule("win32", run=lambda *a, **k: type("R", (), {"returncode": 0})())
    bad = doctor.check_schedule("win32", run=lambda *a, **k: type("R", (), {"returncode": 1})())
    assert ok[0] is True and bad[0] is False and backup.TASK_NAME in bad[1]


@pytest.mark.django_db
def test_doctor_runs_end_to_end(settings, tmp_path):
    settings.SARA_BACKUP_DIR = tmp_path / "b"
    settings.MEDIA_ROOT = tmp_path / "m"
    names = [n for n, _, _ in doctor.run_checks(platform="linux")]
    assert names[:2] == ["python", "database"] and "schedule" not in names and "newest backup" in names


def _login(client, group):
    user = get_user_model().objects.create_user(f"bk_{group}", password="x")
    user.groups.add(Group.objects.get(name=group))
    client.force_login(user)


@pytest.mark.django_db
def test_backups_screen_is_admin_only_and_lists_checks(client, settings, tmp_path):
    settings.SARA_BACKUP_DIR = tmp_path / "b"
    settings.MEDIA_ROOT = tmp_path / "m"
    _login(client, "Coordinator")
    assert client.get("/setup/backups/").status_code in (302, 403)
    client.logout()
    _login(client, "Admin")
    page = client.get("/setup/backups/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "Back up now" in html and 'data-check="database"' in html and "No backups yet." in html
    assert "Backups" in client.get("/").content.decode()


def _have_pg_dump():
    from sara.core import backup

    try:
        return bool(backup.find_tool("pg_dump"))  # the way the product finds it (SARA_PG_BIN, then PATH)
    except backup.BackupError:
        return False


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(not _have_pg_dump(), reason="pg_dump is not installed here")
def test_back_up_now_button_writes_a_backup(client, settings, tmp_path):
    settings.SARA_BACKUP_DIR = tmp_path / "b"
    settings.MEDIA_ROOT = tmp_path / "m"
    _login(client, "Admin")
    resp = client.post("/setup/backups/")
    assert resp.status_code == 302
    assert len(backup.list_backups(tmp_path / "b")) == 1
    assert ".sarabackup" in client.get("/setup/backups/").content.decode()
