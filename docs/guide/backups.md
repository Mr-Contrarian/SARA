# Backups

## Overview

A SARA backup is one file, `SARA-backup-<company>-YYYYMMDD-HHMM.sarabackup`. It holds the whole database and every stored file (issued and returned workbooks, templates, the logo). Restoring it on any SARA install puts that install exactly back to the moment of the backup: the restore replaces, it never merges. The same file moves an install from one machine to another.

## Settings

These go in the install's env file (`sara.env` on Windows, named by `SARA_ENV_FILE`) or in the environment. A real environment variable wins over the file.

1. `SARA_BACKUP_DIR`: the folder backups are written to. Default: a `backups` folder beside the media folder.
2. `SARA_BACKUP_KEEP`: how many backups to keep; older `.sarabackup` files in that folder are deleted after each backup. Default 14. Nothing else in the folder is ever deleted.
3. `SARA_PG_BIN`: the folder that holds `pg_dump`, `pg_restore` and `psql`. Default: found on PATH. The tools must not be older than the database server.
4. `SARA_MEDIA_ROOT`: the folder the stored files live in (this is what the backup copies).

## Back up from the command line

`python manage.py sara_backup` writes one backup and prints its path and size. `--to FOLDER` writes it elsewhere; `--keep N` keeps the newest N there. The file is written under a temporary name and renamed when complete, so a half backup never looks finished. The upload folders (`tmp/`) are left out. It exits with an error and a plain message when it fails, for example when `pg_dump` is not found (the message says where it looked and to set `SARA_PG_BIN`) or is older than the server.

## Restore from the command line

`python manage.py sara_restore FILE` reads the backup's manifest first. It refuses a backup made by a newer SARA ("update SARA first"). It then lists the rows this install has now against the backup's, and asks you to type the company name or `RESTORE`; `--yes` skips the question. Before it changes anything it takes a safety backup of the current install into the backup folder (skipped when the database is empty). Then it replaces the database and moves the current media folder aside to `media.before-restore-<time>`, and brings a backup from an older SARA up to date. If the restore fails after the database was replaced, the safety backup is put back and the message says so. On Windows use the `restore.cmd` shortcut, which stops SARA, restores and starts it again.

## Using the Backups screen

Setup, Backups (Admin only) shows the backup folder, the newest backups with size and date, and the results of the checks below. `Back up now` runs the same code as `sara_backup`. Restore is command-line only; the screen says so.

## The doctor

`python manage.py sara_doctor` prints one line per check, `OK` or `FIX` with what to do: Python version, database reachable, migrations applied, `pg_dump` and `pg_restore` found and not older than the server, media folder writable, backup folder writable, newest backup not more than 2 days old, at least 2 GB free, and (Windows) the `SARA nightly backup` scheduled task exists. It exits with code 0 only when every check is OK.
