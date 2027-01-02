"""Backup and restore (stage 4a6 section 2): one `.sarabackup` file = a zip of `manifest.json`, `database.dump`
(pg_dump custom format) and `media/` (every stored file). The logic lives here so it runs and is tested on
Linux; the Windows scripts only call the management commands.

`db` is a Django database settings dict (default: the default connection). Passing another one is how the
tests restore into a second, empty database."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

import psycopg
from django.conf import settings
from django.db import connection, connections
from django.db.migrations.loader import MigrationLoader

import sara

from .filenames import safe_name

SUFFIX = ".sarabackup"
TASK_NAME = "SARA nightly backup"  # the Windows scheduled task install.ps1 registers and sara_doctor queries
MANIFEST = "manifest.json"
DUMP = "database.dump"
MEDIA_DIR = "media"
SKIP_DIR = "tmp"  # the modules' upload folders (`<module>/tmp/`) are not backed up
DRIVER_HINT = "Set SARA_PG_BIN in sara.env to the folder that holds pg_dump, pg_restore and psql."


class BackupError(Exception):
    """A failure with a plain message for the person running the command."""


# ---- the database and the tools ----------------------------------------------------------------------

def default_db():
    return connection.settings_dict


def _alias(db):
    """The connection alias for `db`; another database is registered under a throw-away alias."""
    if db is None or db is connection.settings_dict:
        return "default"
    alias = f"sara_target_{abs(hash(str(db.get('NAME'))))}"
    if alias not in connections.databases:
        connections.databases[alias] = {**connection.settings_dict, **db}
    return alias


def pg_env(db=None):
    """Environment for the pg tools: the connection comes from PG* variables, never the command line."""
    db = db or default_db()
    env = dict(os.environ)
    for key, name in (("HOST", "PGHOST"), ("PORT", "PGPORT"), ("USER", "PGUSER"), ("PASSWORD", "PGPASSWORD")):
        if db.get(key):
            env[name] = str(db[key])
    env["PGDATABASE"] = str(db["NAME"])
    return env


def _connect(db, dbname=None):
    return psycopg.connect(
        dbname=dbname or db["NAME"], user=db.get("USER") or None, password=db.get("PASSWORD") or None,
        host=db.get("HOST") or None, port=db.get("PORT") or None, autocommit=True)


def find_tool(name, pg_bin=None):
    """Path of pg_dump / pg_restore / psql: in SARA_PG_BIN when set, else on PATH."""
    pg_bin = settings.SARA_PG_BIN if pg_bin is None else pg_bin
    found = shutil.which(name, path=str(pg_bin)) if pg_bin else shutil.which(name)
    if found:
        return Path(found)
    where = f"the folder {pg_bin} (SARA_PG_BIN)" if pg_bin else "PATH (SARA_PG_BIN is not set)"
    raise BackupError(f"{name} was not found. Looked in {where}. {DRIVER_HINT}")


def _major(text):
    m = re.search(r"(\d+)(?:\.\d+)*", text or "")
    return int(m.group(1)) if m else 0


def tool_major(path):
    out = subprocess.run([str(path), "--version"], capture_output=True, text=True, timeout=60)
    return _major(out.stdout)


def server_version(db=None):
    """(text like '17.2', major) of the Postgres server behind `db`."""
    with _connect(db or default_db()) as conn:
        num = conn.execute("SHOW server_version_num").fetchone()[0]
    num = int(num)
    major = num // 10000
    return f"{major}.{num % 10000}", major


def check_tool_version(path, server_major):
    """Refuse a pg tool older than the server: its dump may be wrong or it will refuse outright."""
    mine = tool_major(path)
    if mine and mine < server_major:
        raise BackupError(
            f"{Path(path).name} is version {mine} but the database server is version {server_major}. "
            f"Install the PostgreSQL {server_major} client tools and point SARA_PG_BIN at them.")


def _run(cmd, env, what):
    try:
        out = subprocess.run([str(c) for c in cmd], env=env, capture_output=True, text=True)
    except OSError as exc:
        raise BackupError(f"{what} could not be run: {exc}") from exc
    if out.returncode != 0:
        raise BackupError(f"{what} failed (exit {out.returncode}): {(out.stderr or out.stdout).strip()[-800:]}")
    return out


# ---- what is in the install --------------------------------------------------------------------------

def sara_tables():
    """Table names of every SARA model (core and the modules): the 'main tables' whose rows are counted."""
    from django.apps import apps

    return sorted(
        m._meta.db_table for m in apps.get_models()
        if m._meta.app_label == "core" or m.__module__.startswith("sara.modules.") or m.__module__.startswith("sara.demo"))


def row_counts(db=None):
    counts = {}
    with _connect(db or default_db()) as conn:
        existing = {r[0] for r in conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public'")}
        for table in sara_tables():
            if table in existing:
                counts[table] = conn.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
    return counts


def applied_migrations(db=None):
    """{app: latest applied migration name}; empty for a database with no migration table."""
    latest = {}
    with _connect(db or default_db()) as conn:
        has = conn.execute("SELECT to_regclass('public.django_migrations')").fetchone()[0]
        if not has:
            return {}
        for app, name in conn.execute("SELECT app, name FROM django_migrations ORDER BY id"):
            latest[app] = name
    return latest


def database_is_empty(db=None):
    with _connect(db or default_db()) as conn:
        n = conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'").fetchone()[0]
    return n == 0


def company_name():
    from .models import CompanyDetails

    try:
        name = CompanyDetails.objects.filter(pk=1).values_list("name", flat=True).first()
    except Exception:  # no table yet
        name = ""
    return (name or settings.SARA_COMPANY_NAME or "").strip()


def media_files(media_root):
    """(relative posix path, absolute Path) of every stored file, the modules' `tmp/` folders left out."""
    root = Path(media_root)
    out = []
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if SKIP_DIR in rel.parts[:-1]:
            continue
        out.append((rel.as_posix(), path))
    return out


def backup_dir(to=None):
    return Path(to) if to else Path(settings.SARA_BACKUP_DIR)


def list_backups(folder):
    """The `.sarabackup` files in `folder`, newest first (by name, which carries the time, then mtime)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    files = [p for p in folder.iterdir() if p.is_file() and p.name.endswith(SUFFIX)]
    return sorted(files, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


def prune(folder, keep):
    """Keep the newest `keep` backups; delete older `.sarabackup` files only. Returns what was deleted."""
    gone = []
    for old in list_backups(folder)[max(int(keep), 1):]:
        old.unlink()
        gone.append(old)
    return gone


# ---- backup ------------------------------------------------------------------------------------------

def _stamp(now):
    return now.astimezone().strftime("%Y%m%d-%H%M")


def backup_name(company, now):
    return safe_name(f"SARA-backup-{(company or 'install').replace(' ', '-')}-{_stamp(now)}{SUFFIX}")


def build_manifest(db, media_root, now):
    files = media_files(media_root)
    text, _major_num = server_version(db)
    return {
        "format": 1,
        "sara_version": sara.__version__,
        "company": company_name(),
        "migrations": applied_migrations(db),
        "created_utc": now.astimezone(dt_timezone.utc).isoformat(timespec="seconds"),
        "created_local": now.astimezone().isoformat(timespec="seconds"),
        "postgres_version": text,
        "row_counts": row_counts(db),
        "media_files": len(files),
        "media_bytes": sum(p.stat().st_size for _, p in files),
    }


def private(path):
    """A backup holds every row and document: readable by its owner only (0600). On Windows the install folder's
    user-only ACL (set by install.ps1) does that job, and chmod there only toggles read-only, so it is skipped."""
    if os.name != "nt":
        os.chmod(path, 0o600)


def create_backup(to=None, keep=None, db=None, media_root=None, now=None, apply_retention=True):
    """Write one backup file and return its Path. The zip gets a temporary name and is renamed when complete, so
    a half backup never looks like a backup. Then the newest `keep` backups stay (`.sarabackup` files only)."""
    db = db or default_db()
    media_root = Path(media_root if media_root is not None else settings.MEDIA_ROOT)
    folder = backup_dir(to)
    now = now or datetime.now(dt_timezone.utc)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError(f"The backup folder {folder} cannot be created: {exc}") from exc
    pg_dump = find_tool("pg_dump")
    _, major = server_version(db)
    check_tool_version(pg_dump, major)
    manifest = build_manifest(db, media_root, now)
    base = backup_name(manifest["company"], now)[: -len(SUFFIX)]
    target = folder / f"{base}{SUFFIX}"
    n = 2
    while target.exists():  # two backups in the same minute never overwrite each other
        target = folder / f"{base}-{n}{SUFFIX}"
        n += 1
    partial = target.with_name(target.name + ".partial")
    workdir = Path(tempfile.mkdtemp(prefix="sara-backup-", dir=str(folder)))
    try:
        dump = workdir / DUMP
        _run([pg_dump, "-Fc", "--no-owner", "--no-privileges", "-f", dump], pg_env(db), "pg_dump")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(MANIFEST, json.dumps(manifest, indent=2, sort_keys=True))
            zf.write(dump, DUMP, compress_type=zipfile.ZIP_STORED)
            for rel, path in media_files(media_root):
                zf.write(path, f"{MEDIA_DIR}/{rel}")
        private(partial)
        os.replace(partial, target)
    except BackupError:
        raise
    except OSError as exc:
        raise BackupError(f"The backup could not be written to {folder}: {exc}") from exc
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        if partial.exists():
            partial.unlink()
    if apply_retention:
        prune(folder, settings.SARA_BACKUP_KEEP if keep is None else keep)
    return target


# ---- restore -----------------------------------------------------------------------------------------

def read_manifest(path):
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            if MANIFEST not in names or DUMP not in names:
                raise BackupError(f"{path} is not a SARA backup (no {MANIFEST} or {DUMP} inside).")
            return json.loads(zf.read(MANIFEST))
    except zipfile.BadZipFile as exc:
        raise BackupError(f"{path} is not a SARA backup file (it is not a complete zip): {exc}") from exc
    except FileNotFoundError as exc:
        raise BackupError(f"The backup file {path} does not exist.") from exc
    except ValueError as exc:
        raise BackupError(f"The manifest in {path} cannot be read: {exc}") from exc


def check_compatible(manifest):
    """Refuse a backup that has a migration this code does not have (made by a newer SARA)."""
    known = set(MigrationLoader(None, ignore_no_migrations=True).disk_migrations)
    unknown = [f"{app}.{name}" for app, name in sorted(manifest.get("migrations", {}).items())
               if (app, name) not in known]
    if unknown:
        raise BackupError(
            f"This backup was made by a newer SARA (version {manifest.get('sara_version', '?')}); this one is "
            f"{sara.__version__} and does not have: {', '.join(unknown[:5])}. Update SARA first, then restore.")


def preview(manifest, db=None):
    """Lines showing what a restore replaces: this install's counts against the backup's."""
    current = row_counts(db) if not database_is_empty(db) else {}
    lines = [f"Backup of {manifest.get('company') or 'install'} made {manifest.get('created_local', '?')} "
             f"(SARA {manifest.get('sara_version', '?')}, PostgreSQL {manifest.get('postgres_version', '?')}); "
             f"{manifest.get('media_files', 0)} stored files, {manifest.get('media_bytes', 0)} bytes.",
             "Rows now in this install -> rows in the backup (this install's data is replaced, not merged):"]
    counts = manifest.get("row_counts", {})
    for table in sorted(set(counts) | set(current)):
        if counts.get(table, 0) or current.get(table, 0):
            lines.append(f"  {table}: {current.get(table, 0)} -> {counts.get(table, 0)}")
    return lines


def _stage(path, stage):
    """Unpack the dump and the media of the backup into `stage`; returns (dump path, media folder)."""
    dump = stage / DUMP
    media = stage / MEDIA_DIR
    media.mkdir(parents=True)
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        if bad:
            raise BackupError(f"{path} is damaged: {bad} does not read back correctly. Nothing was changed.")
        with zf.open(DUMP) as src, open(dump, "wb") as out:
            shutil.copyfileobj(src, out)
        for info in zf.infolist():
            if not info.filename.startswith(f"{MEDIA_DIR}/") or info.is_dir():
                continue
            rel = Path(*info.filename.split("/")[1:])
            if rel.is_absolute() or ".." in rel.parts:
                raise BackupError(f"{path} holds a file with an unsafe path ({info.filename}). Nothing was changed.")
            target = media / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    return dump, media


def _reset_schema(db):
    """Drop and recreate `public`, owned by the connecting role."""
    with _connect(db) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
        conn.execute("CREATE SCHEMA public AUTHORIZATION CURRENT_USER")


def _load_dump(dump, db):
    _reset_schema(db)
    pg_restore = find_tool("pg_restore")
    _run([pg_restore, "--no-owner", "--no-privileges", "--exit-on-error", "-d", db["NAME"], dump],
         pg_env(db), "pg_restore")


def _swap_media(staged, media_root, stamp):
    """Move the current media folder aside and put the unpacked one in its place. Returns the folder moved aside."""
    media_root = Path(media_root)
    aside = None
    media_root.parent.mkdir(parents=True, exist_ok=True)
    if media_root.exists():
        aside = media_root.with_name(f"{media_root.name}.before-restore-{stamp}")
        os.replace(media_root, aside)
    os.replace(staged, media_root)
    return aside


def restore_backup(path, db=None, media_root=None, keep_safety_in=None, migrate=True, now=None):
    """Replace this install's database and stored files with the backup's. Returns a dict of what happened.

    Order: read and check the file, take a safety backup of the current install (skipped when the database is
    empty), unpack everything to a staging folder, and only then drop the schema. A failure after the drop puts
    the safety backup back and says so."""
    from django.core.management import call_command

    db = db or default_db()
    media_root = Path(media_root if media_root is not None else settings.MEDIA_ROOT)
    path = Path(path)
    manifest = read_manifest(path)
    check_compatible(manifest)
    pg_restore = find_tool("pg_restore")
    find_tool("pg_dump")
    _, major = server_version(db)
    check_tool_version(pg_restore, major)
    dump_major = manifest.get("postgres_version", "0").split(".")[0]
    if dump_major.isdigit() and int(dump_major) > major:
        raise BackupError(
            f"This backup was made on PostgreSQL {manifest['postgres_version']}; this server is version {major}. "
            f"Restore it on PostgreSQL {dump_major} or newer.")
    now = now or datetime.now(dt_timezone.utc)
    stamp = now.astimezone().strftime("%Y%m%d-%H%M%S")
    folder = backup_dir(keep_safety_in)
    result = {"manifest": manifest, "safety": None, "media_aside": None}
    if not database_is_empty(db):
        result["safety"] = create_backup(to=folder, db=db, media_root=media_root, now=now, apply_retention=False)
    folder.mkdir(parents=True, exist_ok=True)
    media_root.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="sara-restore-", dir=str(media_root.parent)))  # same volume: rename, not copy
    aside = None
    try:
        dump, staged_media = _stage(path, stage)
        try:
            _load_dump(dump, db)
            aside = _swap_media(staged_media, media_root, stamp)
            if migrate:
                call_command("migrate", database=_alias(db), verbosity=0, interactive=False)
        except Exception as exc:
            # Failed after the drop: put the previous install back.
            _undo_media(media_root, aside)
            if result["safety"]:
                try:
                    _load_dump_from_backup(result["safety"], db, media_root, stamp)
                except Exception as exc2:  # the worst case: say exactly where the safety backup is
                    raise BackupError(
                        f"The restore failed ({exc}) and putting the previous data back also failed ({exc2}). "
                        f"Your previous data is in {result['safety']}; restore that file.") from exc
                raise BackupError(
                    f"The restore failed ({exc}). The previous data was put back from {result['safety']}.") from exc
            _reset_schema(db)
            raise BackupError(f"The restore failed ({exc}). The database was empty before, so it is empty again.") from exc
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        connections[_alias(db)].close()
    result["media_aside"] = aside
    return result


def _undo_media(media_root, aside):
    """Put the moved-aside media folder back over a half-restored one."""
    if aside and Path(aside).exists():
        if Path(media_root).exists():
            shutil.rmtree(media_root, ignore_errors=True)
        os.replace(aside, media_root)


def _load_dump_from_backup(backup, db, media_root, stamp):
    """Restore the safety backup's database and media (no compatibility checks, no further safety copy)."""
    stage = Path(tempfile.mkdtemp(prefix="sara-undo-", dir=str(Path(media_root).parent)))
    try:
        dump, staged = _stage(backup, stage)
        _load_dump(dump, db)
        if Path(media_root).exists():
            shutil.rmtree(media_root, ignore_errors=True)
        os.replace(staged, media_root)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
