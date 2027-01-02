"""Stage 4a6 section 2: backup, restore, retention, the newer-SARA refusal and the failed-restore rollback.

Tests marked pg_tools need pg_dump and pg_restore and are skipped (with the reason shown) when they are not found."""
import hashlib
import json
import os
import shutil
import stat
import uuid
import zipfile
from pathlib import Path

import psycopg
import pytest
from django.core.management import CommandError, call_command
from django.db import connection

from sara.core import backup
from sara.core.models import Client, CompanyDetails, Contract
from sara.core.tests.helpers import make_asset, make_contract, make_site

def _have_pg_tools():
    """The way the product finds them: SARA_PG_BIN first, then PATH."""
    try:
        return bool(backup.find_tool("pg_dump") and backup.find_tool("pg_restore"))
    except backup.BackupError:
        return False


HAVE_PG_TOOLS = _have_pg_tools()
needs_pg = pytest.mark.skipif(not HAVE_PG_TOOLS, reason="pg_dump / pg_restore are not installed here")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def env(settings, tmp_path):
    """Media, backups and a second folder for the restore target, all under tmp_path."""
    settings.MEDIA_ROOT = tmp_path / "data" / "media"
    settings.SARA_BACKUP_DIR = tmp_path / "data" / "backups"
    settings.SARA_BACKUP_KEEP = 14
    settings.MEDIA_ROOT.mkdir(parents=True)
    return tmp_path


def put_file(rel, data):
    from django.conf import settings

    target = Path(settings.MEDIA_ROOT) / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def counts():
    return backup.row_counts()


def populate():
    contract = make_contract("BK1")
    site = make_site(contract)
    for _ in range(3):
        make_asset(site)
    return contract


@needs_pg
@pytest.mark.django_db(transaction=True)
def test_round_trip_restores_rows_and_files(env):
    populate()
    company = CompanyDetails.load()
    company.name = "Acme Security"
    company.save()
    keep = put_file("workbooks/round-1.xlsx", b"original workbook bytes")
    put_file("returns/r1.xlsx", b"returned")
    put_file("customer_templates/tmp/upload.xlsx", b"an unfinished upload")  # a tmp folder: left out
    before_counts, before_hash = counts(), sha(keep)

    path = backup.create_backup()
    assert path.parent == env / "data" / "backups"
    assert path.name.startswith("SARA-backup-Acme-Security-") and path.name.endswith(".sarabackup")
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        manifest = json.loads(zf.read("manifest.json"))
    assert "database.dump" in names and "media/workbooks/round-1.xlsx" in names
    assert not [n for n in names if "/tmp/" in n]
    assert set(manifest) >= {"sara_version", "migrations", "created_utc", "created_local", "postgres_version",
                             "row_counts", "media_files", "media_bytes", "company"}
    assert manifest["media_files"] == 2 and manifest["media_bytes"] == len(b"original workbook bytes") + len(b"returned")
    assert manifest["row_counts"] == before_counts and manifest["row_counts"]["core_asset"] == 3
    assert manifest["migrations"]["core"] and manifest["migrations"]["rounds"]
    assert manifest["postgres_version"].split(".")[0].isdigit()

    # change and delete data and a stored file
    from sara.core.models import Asset

    Asset.objects.all().delete()
    Contract.objects.all().delete()
    keep.write_bytes(b"changed")
    (env / "data" / "media" / "returns" / "r1.xlsx").unlink()
    put_file("extra.txt", b"not in the backup")
    assert counts() != before_counts

    call_command("sara_restore", str(path), "--yes")

    assert counts() == before_counts
    assert sha(keep) == before_hash
    assert (env / "data" / "media" / "returns" / "r1.xlsx").read_bytes() == b"returned"
    assert not (env / "data" / "media" / "extra.txt").exists()
    aside = list((env / "data").glob("media.before-restore-*"))
    assert len(aside) == 1 and (aside[0] / "extra.txt").exists()  # the moved-aside folder is the pre-restore state
    assert len(backup.list_backups(env / "data" / "backups")) == 2  # the backup and the safety backup


@needs_pg
@pytest.mark.django_db(transaction=True)
def test_restore_asks_for_confirmation(env, monkeypatch, capsys):
    populate()
    path = backup.create_backup()
    monkeypatch.setattr("builtins.input", lambda prompt="": "no")
    with pytest.raises(CommandError, match="Not confirmed"):
        call_command("sara_restore", str(path))
    out = capsys.readouterr().out
    assert "core_asset: 3 -> 3" in out
    monkeypatch.setattr("builtins.input", lambda prompt="": "RESTORE")
    call_command("sara_restore", str(path))
    assert counts()["core_asset"] == 3


@needs_pg
@pytest.mark.django_db(transaction=True)
def test_backup_is_written_to_a_temp_name_then_renamed(env, monkeypatch):
    populate()
    seen = {}
    real = os.replace

    def spy(src, dst):
        seen["src"], seen["dst"] = Path(src), Path(dst)
        assert Path(src).exists() and not Path(dst).exists()  # complete under the temp name, final name not there yet
        assert not str(src).endswith(backup.SUFFIX)
        return real(src, dst)

    monkeypatch.setattr(backup.os, "replace", spy)
    path = backup.create_backup()
    assert seen["dst"] == path and path.exists() and not seen["src"].exists()

    def fail(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(backup.os, "replace", fail)
    before = {p.name for p in path.parent.iterdir()}
    with pytest.raises(backup.BackupError, match="disk full"):
        backup.create_backup(now=backup.datetime(2030, 1, 1, tzinfo=backup.dt_timezone.utc))
    assert {p.name for p in path.parent.iterdir()} == before  # no half file, no leftover work folder


@needs_pg
@pytest.mark.django_db(transaction=True)
def test_same_minute_backups_do_not_overwrite(env):
    populate()
    now = backup.datetime(2030, 5, 1, 12, 0, tzinfo=backup.dt_timezone.utc)
    a = backup.create_backup(now=now)
    b = backup.create_backup(now=now)
    assert a != b and a.exists() and b.exists()


def test_retention_deletes_only_older_sarabackup_files(tmp_path):
    folder = tmp_path / "b"
    folder.mkdir()
    names = [f"SARA-backup-x-2030010{n}-1200.sarabackup" for n in range(1, 6)]
    for n, name in enumerate(names):
        p = folder / name
        p.write_bytes(b"x")
        os.utime(p, (1_700_000_000 + n * 100, 1_700_000_000 + n * 100))
    others = ["notes.txt", "SARA-backup-x-20300101-1200.sarabackup.partial", "keepme.zip", "backup.sarabackup.bak"]
    for name in others:
        (folder / name).write_bytes(b"y")
    (folder / "sub").mkdir()
    gone = backup.prune(folder, 2)
    assert sorted(p.name for p in gone) == sorted(names[:3])
    assert sorted(p.name for p in folder.iterdir()) == sorted(names[3:] + others + ["sub"])


@needs_pg
@pytest.mark.django_db(transaction=True)
def test_backup_command_keep_and_output(env, capsys):
    populate()
    for n in range(3):
        call_command("sara_backup", "--keep", "2", "--to", str(env / "elsewhere"))
    assert len(backup.list_backups(env / "elsewhere")) == 2
    assert ".sarabackup" in capsys.readouterr().out


@needs_pg
@pytest.mark.django_db(transaction=True)
def test_backup_from_a_newer_sara_is_refused(env):
    populate()
    path = backup.create_backup()
    newer = env / "newer.sarabackup"
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(newer, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "manifest.json":
                m = json.loads(data)
                m["migrations"]["core"] = "9999_from_the_future"
                data = json.dumps(m).encode()
            dst.writestr(item, data)
    before = counts()
    with pytest.raises(CommandError, match="newer SARA.*Update SARA first"):
        call_command("sara_restore", str(newer), "--yes")
    assert counts() == before
    assert len(backup.list_backups(env / "data" / "backups")) == 1  # no safety backup taken either


def test_not_a_backup_file_is_refused(tmp_path):
    bad = tmp_path / "x.sarabackup"
    bad.write_bytes(b"not a zip")
    with pytest.raises(backup.BackupError, match="not a SARA backup"):
        backup.read_manifest(bad)
    with pytest.raises(backup.BackupError, match="does not exist"):
        backup.read_manifest(tmp_path / "missing.sarabackup")
    empty = tmp_path / "e.sarabackup"
    with zipfile.ZipFile(empty, "w") as zf:
        zf.writestr("hello.txt", "x")
    with pytest.raises(backup.BackupError, match="not a SARA backup"):
        backup.read_manifest(empty)


@needs_pg
@pytest.mark.django_db(transaction=True)
def test_failed_restore_after_the_drop_puts_the_safety_backup_back(env):
    populate()
    kept = put_file("workbooks/keep.xlsx", b"still here")
    path = backup.create_backup()
    broken = env / "broken.sarabackup"
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(broken, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            dst.writestr(item, b"this is not a pg_dump archive" if item.filename == "database.dump" else data)
    Client.objects.create(name="Added after", code="ADDED")  # current state differs from the backup
    before = counts()

    with pytest.raises(CommandError, match="restore failed.*previous data was put back from"):
        call_command("sara_restore", str(broken), "--yes")

    assert counts() == before
    assert Client.objects.filter(code="ADDED").exists()
    assert kept.read_bytes() == b"still here"
    assert not list((env / "data").glob("media.restoring*"))


@needs_pg
@pytest.mark.django_db(transaction=True)
def test_restore_into_an_empty_database_needs_no_safety_backup(env):
    populate()
    path = backup.create_backup()
    before = counts()
    name = f"{connection.settings_dict['NAME']}_empty_{uuid.uuid4().hex[:6]}"
    db = {**connection.settings_dict, "NAME": name}
    with _admin().cursor() as cur:  # a brand new database with nothing in it
        cur.execute(f'CREATE DATABASE "{name}"')
    try:
        media2 = env / "other" / "media"
        result = backup.restore_backup(path, db=db, media_root=media2, keep_safety_in=env / "other" / "backups",
                                        migrate=False)  # the same code version: nothing to migrate, and pytest forbids a second alias
        assert result["safety"] is None and result["media_aside"] is None
        assert backup.row_counts(db) == before
        assert not (env / "other" / "backups").exists() or not backup.list_backups(env / "other" / "backups")
    finally:
        from django.db import connections

        for alias in [a for a in connections.databases if a.startswith("sara_target_")]:
            connections[alias].close()
        with _admin().cursor() as cur:
            cur.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


class _admin:
    """A plain autocommit connection to the server's `postgres` database (to create and drop test databases)."""

    def __init__(self):
        cfg = connection.settings_dict
        self.conn = psycopg.connect(dbname="postgres", user=cfg.get("USER") or None, password=cfg.get("PASSWORD") or None,
                                    host=cfg.get("HOST") or None, port=cfg.get("PORT") or None, autocommit=True)

    def cursor(self):
        return self.conn.cursor()


# ---- tests that need no pg tools -----------------------------------------------------------------------

def _fake_tool(folder, name, version_line):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(f'#!/bin/sh\necho "{version_line}"\n')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_missing_pg_dump_says_where_it_looked(tmp_path, settings):
    settings.SARA_PG_BIN = str(tmp_path / "empty")
    with pytest.raises(backup.BackupError) as exc:
        backup.find_tool("pg_dump")
    assert str(tmp_path / "empty") in str(exc.value) and "SARA_PG_BIN" in str(exc.value)
    settings.SARA_PG_BIN = ""
    monkey_path = os.environ["PATH"]
    try:
        os.environ["PATH"] = str(tmp_path)
        with pytest.raises(backup.BackupError, match="PATH.*SARA_PG_BIN"):
            backup.find_tool("pg_dump")
    finally:
        os.environ["PATH"] = monkey_path


def test_pg_dump_older_than_the_server_is_refused(tmp_path, settings):
    settings.SARA_PG_BIN = str(tmp_path / "old")
    path = _fake_tool(tmp_path / "old", "pg_dump", "pg_dump (PostgreSQL) 9.6.24")
    assert backup.find_tool("pg_dump") == path
    with pytest.raises(backup.BackupError, match=r"pg_dump is version 9 but the database server is version 17"):
        backup.check_tool_version(path, 17)
    backup.check_tool_version(path, 9)  # same version is fine


def test_backup_name_is_windows_safe():
    now = backup.datetime(2030, 1, 2, 3, 4, tzinfo=backup.dt_timezone.utc)
    name = backup.backup_name('A/B: "C"?.', now)
    assert name.endswith(".sarabackup") and not set('<>:"/\\|?*') & set(name)
    assert backup.backup_name("", now).startswith("SARA-backup-install-")


@pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX; on Windows the install folder's ACL does this")
@needs_pg
@pytest.mark.django_db(transaction=True)
def test_backup_file_is_readable_by_its_owner_only(env):
    populate()
    path = backup.create_backup()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX")
def test_private_sets_owner_only(tmp_path):
    f = tmp_path / "x.sarabackup"
    f.write_bytes(b"x")
    f.chmod(0o644)
    backup.private(f)
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
