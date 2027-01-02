"""`sara_doctor` checks (stage 4a6 section 2.3). Each check returns (ok, message): the message says what is fine, or
what to do. The tools, the clock and the platform are passed in so tests can fake them."""
import shutil
import subprocess
import sys
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from . import backup

MIN_PYTHON = (3, 12)
STALE_AFTER_DAYS = 2
MIN_FREE_BYTES = 2 * 1024 ** 3


def _writable(folder, create=False):
    folder = Path(folder)
    try:
        if create:
            folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".sara-write-test"
        probe.write_text("x")
        probe.unlink()
        return True, ""
    except OSError as exc:
        return False, str(exc)


def check_python(version=None):
    version = version or sys.version_info[:3]
    text = ".".join(str(n) for n in version[:3])
    if tuple(version[:2]) < MIN_PYTHON:
        return False, f"Python {text} is too old. Install Python 3.12 or newer."
    return True, f"Python {text}"


def check_database():
    try:
        connection.ensure_connection()
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
        return True, "Database reachable"
    except Exception as exc:
        return False, f"The database cannot be reached ({exc}). Check DATABASE_URL in sara.env and that PostgreSQL is running."


def check_migrations():
    try:
        plan = MigrationExecutor(connection).migration_plan(MigrationExecutor(connection).loader.graph.leaf_nodes())
    except Exception as exc:
        return False, f"Migrations cannot be checked ({exc})."
    if plan:
        return False, f"{len(plan)} migration(s) are not applied. Run: python manage.py migrate"
    return True, "Migrations applied"


def check_tool(name, server_major=None, pg_bin=None):
    try:
        path = backup.find_tool(name, pg_bin=pg_bin)
        if server_major is None:
            _, server_major = backup.server_version()
        backup.check_tool_version(path, server_major)
    except backup.BackupError as exc:
        return False, str(exc)
    except Exception as exc:
        return False, f"{name} could not be checked ({exc})."
    return True, f"{name} found ({path})"


def check_media():
    ok, why = _writable(settings.MEDIA_ROOT, create=True)
    if ok:
        return True, f"Media folder writable ({settings.MEDIA_ROOT})"
    return False, f"The media folder {settings.MEDIA_ROOT} is not writable ({why}). Check SARA_MEDIA_ROOT and the folder's permissions."


def check_backup_folder():
    ok, why = _writable(backup.backup_dir(), create=True)
    if ok:
        return True, f"Backup folder writable ({backup.backup_dir()})"
    return False, f"The backup folder {backup.backup_dir()} is not writable ({why}). Check SARA_BACKUP_DIR."


def check_newest_backup(now=None):
    now = now or datetime.now(dt_timezone.utc)
    files = backup.list_backups(backup.backup_dir())
    if not files:
        return False, "No backup yet. Run a backup now (Setup > Backups, or the 'SARA backup now' shortcut)."
    newest = files[0]
    mtime = datetime.fromtimestamp(newest.stat().st_mtime, dt_timezone.utc)
    age = now - mtime
    if age.total_seconds() > STALE_AFTER_DAYS * 86400:
        return False, (f"The newest backup is {age.days} days old ({newest.name}). "
                       "Check the 'SARA nightly backup' task, or back up now.")
    hours = int(age.total_seconds() // 3600)
    return True, f"Newest backup is {hours} hour(s) old ({newest.name})"


def check_disk(usage=None):
    folder = Path(settings.MEDIA_ROOT)
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    free = (usage or shutil.disk_usage)(folder).free
    gb = free / 1024 ** 3
    if free < MIN_FREE_BYTES:
        return False, f"Only {gb:.1f} GB free on the drive holding {folder}. Free up space (backups need room)."
    return True, f"{gb:.0f} GB free"


def check_schedule(platform=None, run=None):
    """Windows only: the scheduled task exists."""
    platform = platform or sys.platform
    if not platform.startswith("win"):
        return None
    run = run or subprocess.run
    try:
        out = run(["schtasks", "/Query", "/TN", backup.TASK_NAME], capture_output=True, text=True)
        found = out.returncode == 0
    except OSError:
        found = False
    if found:
        return True, f"Scheduled task '{backup.TASK_NAME}' exists"
    return False, f"The scheduled task '{backup.TASK_NAME}' is missing. Run install.cmd again, or create it in Task Scheduler."


def run_checks(now=None, platform=None, run=None, python_version=None, usage=None, pg_bin=None):
    """[(name, ok, message)] in a fixed order; the schedule check is left out off Windows."""
    db_ok, db_msg = check_database()
    results = [("python", *check_python(python_version)), ("database", db_ok, db_msg)]
    if db_ok:
        results.append(("migrations", *check_migrations()))
        major = None
        try:
            _, major = backup.server_version()
        except Exception:
            pass
        results.append(("pg_dump", *check_tool("pg_dump", major, pg_bin)))
        results.append(("pg_restore", *check_tool("pg_restore", major, pg_bin)))
    else:
        results.append(("pg_dump", *check_tool("pg_dump", 0, pg_bin)))
        results.append(("pg_restore", *check_tool("pg_restore", 0, pg_bin)))
    results += [
        ("media", *check_media()),
        ("backup folder", *check_backup_folder()),
        ("newest backup", *check_newest_backup(now)),
        ("disk", *check_disk(usage)),
    ]
    sched = check_schedule(platform, run)
    if sched is not None:
        results.append(("schedule", *sched))
    return results
