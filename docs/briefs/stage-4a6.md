# Stage 4a6 brief: Windows 11 laptop install, backup and restore

Agreed by Caleb: 4a6 "Windows 11 install" after 4d (2027-01-01); plan reorganised for the
contractor-for-FM workflow with the Windows install first and backup/restore brought forward from
stage 5 (2027-01-02). Target: a technician's or coordinator's Windows 11 laptop (the user has
local admin; Microsoft 365 Excel; no macros assumed), one user, SARA reached in the browser at
`http://127.0.0.1:8100`, working offline. Stage page: `projects/sara/stage-4a6`. Base: branch
`stage-4d-packages` (its last commit; not yet merged). Branch: `stage-4a6-windows`. Spec: 9
(packaging, backups), 11a, 13 stage 5 (backup and restore part only).

Loop link: the same install (data and stored files) moves from the machine it was built on to a
Windows laptop with one backup file, and is backed up every night there. Scenario step: 24 (new).

Rules for this stage: no new Python dependency (record it if you believe one is unavoidable and
stop instead of adding it). Everything Windows-specific stays a thin PowerShell layer; the logic
is in Python management commands that run and are tested on Linux. You cannot run PowerShell in
your VM: keep the scripts short and plain, and test what you can from Python (below).

## 1. Settings from an env file (core)

1. `sara/settings.py` reads `KEY=VALUE` lines from the file named by `SARA_ENV_FILE` when set
   (blank lines and `#` comments ignored; real environment variables win). No new dependency.
2. New optional settings: `SARA_BACKUP_DIR` (default `<media root>/../backups`), `SARA_BACKUP_KEEP`
   (default 14), `SARA_PG_BIN` (folder holding `pg_dump`, `pg_restore`, `psql`; default: found on
   PATH). Add each to the guide.
3. With `DEBUG=0` a local install still serves static and media files: document and use
   `runserver 127.0.0.1:8100 --noreload --insecure` for the local single-user install (bound to
   127.0.0.1 only; stage 5 Docker uses a proper server). Media must be served when `DEBUG=0` and
   `SARA_LOCAL=1` (login still required for every media URL that is not static).

## 2. Backup and restore (core management commands)

1. `python manage.py sara_backup [--to DIR] [--keep N]` writes one file
   `SARA-backup-<company or "install">-YYYYMMDD-HHMM.sarabackup`: a zip with `manifest.json`
   (SARA version, the latest applied migration per app, created at (UTC and local), Postgres
   server version, row counts of the main tables, media file count and size), `database.dump`
   (`pg_dump -Fc --no-owner --no-privileges`) and `media/` (every stored file, paths kept, the
   module `tmp/` upload folders left out). Written to a temp name then renamed, so a half backup
   never looks complete. Then keeps the newest N backups in that folder and deletes older
   `.sarabackup` files only (never anything else). Prints the path and size. Exit code non-zero
   on any failure with a plain message (pg_dump not found: say where it looked and how to set
   `SARA_PG_BIN`; pg_dump older than the server: say so).
2. `python manage.py sara_restore FILE [--yes]`: reads the manifest first and refuses a backup
   whose migrations this code does not have (made by a newer SARA: "update SARA first"). Shows
   what will be replaced (the manifest's counts against this install's) and asks to type the
   company name or `RESTORE` unless `--yes`. Takes a safety backup of the current install first
   (skipped when the database is empty). Then replaces, never merges: drops and recreates the
   `public` schema owned by the connecting role, `pg_restore --no-owner --no-privileges`, moves
   the current media folder aside to `media.before-restore-<time>` and unpacks the backup's;
   then `migrate` (a backup from an older SARA is brought up to date). On failure after the drop:
   restore the safety backup and say so.
3. `python manage.py sara_doctor`: one line per check, OK or the fix: Python version, database
   reachable, migrations applied, `pg_dump`/`pg_restore` found and not older than the server,
   media folder writable, backup folder writable, newest backup age (warn over 2 days), free disk
   space (warn under 2 GB), on Windows whether the `SARA nightly backup` scheduled task exists
   (query with `schtasks /Query /TN`; skipped elsewhere). Exit code 0 only when all OK.
4. Screen: Setup > Backups (Admin only): the backup folder, the newest backups with size and date,
   `Back up now` (runs the same code), and the doctor's results. Restore is command-line only
   (the shortcut in section 3 offers it); the screen says so.
5. Windows safety in code: every file name SARA writes to disk (media, backups, exports) avoids
   `<>:"/\|?*`, trailing dots or spaces and reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-9,
   `LPT1`-9); paths built with `pathlib`, no hard-coded `/`, no POSIX-only calls. Search the code
   for these and fix what you find; list it in the report.

## 3. Windows scripts (`scripts/windows/`)

Plain PowerShell 5.1 (ships with Windows 11), each under about 150 lines, run with
`powershell -ExecutionPolicy Bypass -File ...` from a `.cmd` wrapper of the same name so a user
can double-click.

1. `install.ps1 [-InstallDir <path>] [-Wheels <folder>]` (default `%LOCALAPPDATA%\SARA`):
   - checks for Python 3.12+ (`py -3`) and PostgreSQL 16+ (`psql --version` or the standard
     `C:\Program Files\PostgreSQL\<n>\bin`); when missing, installs with `winget` when present
     (`Python.Python.3.12`, `PostgreSQL.PostgreSQL.16`), otherwise stops with the download pages;
   - copies the app to `<InstallDir>\app`, creates `<InstallDir>\venv`, `pip install -r
     requirements.txt` (from `-Wheels` with `--no-index --find-links` when given, for offline
     sites);
   - asks once for the PostgreSQL superuser password (never saved), creates role `sara` with a
     random password and database `sara`;
   - writes `<InstallDir>\sara.env` (DATABASE_URL, a random SECRET_KEY, `DEBUG=0`, `SARA_LOCAL=1`,
     `SARA_MEDIA_ROOT=<InstallDir>\data\media`, `SARA_BACKUP_DIR=<InstallDir>\data\backups`,
     `SARA_PG_BIN`), readable by the current user only (`icacls`);
   - runs `migrate`, `collectstatic --noinput`, then `createsuperuser` interactively;
   - registers the scheduled task `SARA nightly backup` (daily 12:30, "run as soon as possible
     after a missed start", current user, runs `backup.cmd`);
   - creates Start menu shortcuts `SARA` (start.cmd) and `SARA backup now`.
2. `start.ps1`: starts the server hidden if nothing listens on 8100, waits until it answers, opens
   the default browser. `stop.ps1` stops it. Logs to `<InstallDir>\logs\server.log` (rotated at
   start, keep 5).
3. `backup.ps1` runs `sara_backup` with the env file; `restore.ps1 <file>` stops the server, runs
   `sara_restore`, starts it again; `doctor.ps1` runs `sara_doctor`.
4. `update.ps1 <new app folder or zip>`: backup first, stop, replace `app`, pip install,
   `migrate`, `collectstatic`, start; on failure put the old `app` back and say so.
5. `scripts/build_wheels.py` (run on any machine with internet): `pip download` the pinned
   requirements for `win_amd64` and Python 3.12 into `dist/wheels` and zips the app plus wheels
   as `SARA-windows-<version>.zip` (no `.git`, no media, no tests' output).
6. Tests you can write without Windows: each `.ps1` parses as text with the required steps
   present (a table-driven test that the install script names every step above, the scheduled task
   name matches what `sara_doctor` queries, the env keys written match the settings read), and the
   `.cmd` wrappers point at existing scripts. Keep CRLF line endings for `.ps1`/`.cmd`
   (`.gitattributes`).

## 4. Guide

`docs/guide/install-windows.md`: what the laptop needs, install steps with the offline option,
first login, moving an existing install onto the laptop (back up on the old machine with
`sara_backup`, copy the file, `restore.ps1`), the nightly backup and where files live, updating,
`doctor`, and a short "if it will not start" list. `docs/guide/backups.md` for the commands and
the screen.

## 5. Tests and scenario

1. Env file: parsed, comments and blanks ignored, real environment wins.
2. Backup/restore round trip against the test Postgres (needs `pg_dump`/`pg_restore`: find them
   as the command does; tests that need them are marked `pg_tools` and skip with a visible reason
   when not found; `make check` in your VM must run them, not skip them): build the scenario
   install with stored files, back up, change and delete data and a stored file, restore: every
   row count and a file hash match the backup; the manifest is complete; the temp-then-rename
   and retention rules (only `.sarabackup` files deleted); a backup from a "newer" SARA (manifest
   with an unknown migration) is refused; a restore that fails after the drop puts the safety
   backup back.
3. Doctor: each check's OK and failing message (fakes for the tools and the clock).
4. File names: the sanitiser on every reserved case; a test that every code path that writes a
   stored file uses it.
5. Scenario step 24 (`test_24_backup_and_move`): back up the scenario install, restore it into a
   second empty database, the scenario's reports and a round workbook come out the same there.
6. `make check` green (`-n auto`), coverage floors held, `lint-imports` (no contract loosened),
   `check_help` (the two guide pages), `makemigrations --check` clean.
