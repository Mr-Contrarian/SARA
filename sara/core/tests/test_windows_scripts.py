"""Stage 4a6 section 3: the Windows scripts cannot run here, so check them as text."""
import re
import zipfile
from pathlib import Path

import pytest
from django.conf import settings

from sara.core import backup

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "windows"
NAMES = ["install", "start", "stop", "backup", "restore", "doctor", "update"]


def text(name):
    return (SCRIPTS / name).read_text(encoding="ascii")


@pytest.mark.parametrize("name", NAMES)
def test_wrapper_points_at_an_existing_script(name):
    raw = (SCRIPTS / f"{name}.cmd").read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    assert f"{name}.ps1".encode() in raw and b"-ExecutionPolicy Bypass" in raw
    assert (SCRIPTS / f"{name}.ps1").is_file()


@pytest.mark.parametrize("path", sorted(SCRIPTS.glob("*.ps1")))
def test_scripts_are_short_ascii_crlf_and_balanced(path):
    raw = path.read_bytes()
    raw.decode("ascii")  # PowerShell 5.1 reads BOM-less files as ANSI: keep to ASCII
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    assert len(raw.splitlines()) <= 150
    body = re.sub(r"'[^']*'|\"[^\"]*\"|#.*", "", raw.decode())
    for a, b in ("{}", "()"):
        assert body.count(a) == body.count(b), f"{path.name}: unbalanced {a}{b}"


INSTALL_STEPS = [
    ("python 3.12 via py -3", "py -3", "sys.version_info >= (3,12)"),
    ("python installed with winget", "Python.Python.3.12"),
    ("postgres 16 via winget", "PostgreSQL.PostgreSQL.16"),
    ("download pages when winget missing", "python.org/downloads", "postgresql.org/download"),
    ("psql lookup and standard folder", "psql.exe", r"C:\Program Files\PostgreSQL"),
    ("default install dir", "LOCALAPPDATA", "'SARA'"),
    ("-Wheels offline", "--no-index --find-links", "$Wheels"),
    ("app venv data", "'app'", "'venv'", "'data'"),
    ("pip install requirements", "pip install", "requirements.txt"),
    ("superuser password asked once, not saved", "Read-Host", "-AsSecureString", "Remove-Item Env:PGPASSWORD"),
    ("role and database sara", "CREATE ROLE sara", "CREATE DATABASE sara"),
    ("random secrets", "New-Secret"),
    ("env file perms", "icacls", "/inheritance:r"),
    ("migrate collectstatic createsuperuser", "manage.py migrate", "manage.py collectstatic --noinput", "manage.py createsuperuser"),
    ("scheduled task", "Register-ScheduledTask", "-Daily -At '12:30'", "-StartWhenAvailable", "backup.cmd"),
    ("start menu", "Start Menu", "'SARA backup now'", "start.cmd"),
]


@pytest.mark.parametrize("step", INSTALL_STEPS, ids=[s[0] for s in INSTALL_STEPS])
def test_install_script_names_every_step(step):
    body = text("install.ps1")
    for needle in step[1:]:
        assert needle in body, f"install.ps1 lacks {needle!r} ({step[0]})"


def test_install_parameters():
    body = text("install.ps1")
    assert re.search(r"\[string\]\$InstallDir", body) and re.search(r"\[string\]\$Wheels", body)


def test_scheduled_task_name_matches_the_doctor():
    assert f"'{backup.TASK_NAME}'" in text("install.ps1")


def test_env_keys_written_are_the_ones_settings_reads():
    written = set(re.findall(r'"?\'?([A-Z_]+)=', text("install.ps1")))
    written &= {"DATABASE_URL", "SECRET_KEY", "DEBUG", "SARA_LOCAL", "SARA_MEDIA_ROOT", "SARA_BACKUP_DIR", "SARA_PG_BIN"}
    assert written == {"DATABASE_URL", "SECRET_KEY", "DEBUG", "SARA_LOCAL", "SARA_MEDIA_ROOT", "SARA_BACKUP_DIR", "SARA_PG_BIN"}
    source = (Path(settings.BASE_DIR) / "sara" / "settings.py").read_text()
    for key in written:
        assert f'"{key}"' in source or key == "DATABASE_URL"  # DATABASE_URL is read by dj_database_url
    assert "DEBUG=0" in text("install.ps1") and "SARA_LOCAL=1" in text("install.ps1")


def test_start_script():
    body = text("start.ps1")
    assert "--noreload" in body and "--insecure" in body and "127.0.0.1:$Port" in body
    assert "server.log" in body and "Start-Process \"http://127.0.0.1" in body and "Test-SaraUp" in body
    assert "$i = 5" in body  # keep 5 old logs
    assert "Port = 8100" in text("common.ps1")


def test_other_scripts_call_the_commands():
    assert "sara_backup" in text("backup.ps1")
    assert "sara_doctor" in text("doctor.ps1")
    restore = text("restore.ps1")
    assert "Stop-Sara" in restore and "sara_restore" in restore and "start.ps1" in restore
    update = text("update.ps1")
    order = [update.index(s) for s in ("Invoke-Manage sara_backup", "Stop-Sara\n", "Move-Item $App $old", "-m pip install",
                                                       "Invoke-Manage migrate", "Invoke-Manage collectstatic", "& (Join-Path $PSScriptRoot 'start.ps1')")]
    assert order == sorted(order)
    assert "Move-Item $old $App" in update  # rollback
    assert "Stop-Process" in text("common.ps1")


def test_build_wheels_zip(tmp_path, monkeypatch):
    import importlib.util

    root = Path(settings.BASE_DIR)
    spec = importlib.util.spec_from_file_location("build_wheels", root / "scripts" / "build_wheels.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    (wheels / "Django-5.2-py3-none-any.whl").write_bytes(b"w")
    zip_path = mod.build(out_dir=tmp_path / "out", wheels=wheels)
    names = zipfile.ZipFile(zip_path).namelist()
    assert zip_path.name == f"SARA-windows-{mod.version()}.zip"
    assert "SARA/manage.py" in names and "SARA/scripts/windows/install.ps1" in names
    assert "SARA/wheels/Django-5.2-py3-none-any.whl" in names
    assert not [n for n in names if "/.git/" in n or "/media/" in n or n.endswith(".pyc") or "/dist/" in n or "/out/" in n]
    cmd = []
    monkeypatch.setattr(mod.subprocess, "run", lambda c, check: cmd.extend(c))
    mod.download_wheels(tmp_path / "w2")
    assert "win_amd64" in cmd and "3.12" in cmd and "--only-binary=:all:" in cmd
    assert "tzdata" in cmd  # Django needs it on Windows; the marker on Django's pin is not followed when building elsewhere
    assert cmd.index("tzdata") < cmd.index("-d")  # a requirement, not the value of an option
