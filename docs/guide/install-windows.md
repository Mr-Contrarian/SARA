# Install on a Windows laptop

## Overview

SARA runs on one Windows 11 laptop for one user. You open it in the browser at `http://127.0.0.1:8100`; it works offline and is reachable from that laptop only. Everything lives under one folder, by default `%LOCALAPPDATA%\SARA`: `app` (the program), `venv` (its Python), `data\media` (stored files), `data\backups`, `logs` and `sara.env` (the settings). The scripts are in `app\scripts\windows`; each has a `.cmd` of the same name you can double-click.

## What the laptop needs

1. Windows 11, local administrator rights for the install, Microsoft 365 Excel (no macros are used).
2. Python 3.12 or newer and PostgreSQL 16 or newer. The install installs both with `winget` when they are missing; with no `winget` it stops and gives the download pages, and you run it again after installing them.
3. About 2 GB free disk space, more for backups.

## Installing

1. Unpack `SARA-windows-<version>.zip` (or copy the SARA folder) somewhere, for example the Desktop.
2. Double-click `scripts\windows\install.cmd`. To choose another folder run `install.ps1 -InstallDir D:\SARA` from PowerShell.
3. For a laptop with no internet, build the package on a machine that has it with `python scripts/build_wheels.py`. That downloads every required package for Windows and Python 3.12 into `dist\wheels` and writes `dist\SARA-windows-<version>.zip` with the wheels inside. On the laptop run `install.ps1 -Wheels <folder of wheels>`; PostgreSQL and Python must already be installed.
4. The install asks once for the PostgreSQL superuser (`postgres`) password. It is used to create the database role `sara` and the database `sara`, and is never saved. It then writes `sara.env` (database URL with a random password, a random secret key, `DEBUG=0`, `SARA_LOCAL=1`, and the media, backup and PostgreSQL tool folders), readable by your Windows user only, and prepares the database and files.
5. It asks you to create the first user: that is the Admin. Choose a strong password.
6. It adds a daily 12:30 task, `SARA nightly backup` (it runs as soon as possible if the laptop was off at 12:30), and two Start menu shortcuts: `SARA` and `SARA backup now`.

## First login

Open `SARA` from the Start menu. The server starts hidden, the browser opens, and you sign in with the user you created. Setup, Company details is the first screen to fill in; the company name then shows in the header and in backup file names. `stop.cmd` stops the server; restarting the laptop also stops it.

## Moving an existing install onto the laptop

1. On the old machine run `python manage.py sara_backup` (or Setup, Backups, Back up now). Copy the `.sarabackup` file it names to the laptop.
2. Install SARA on the laptop as above (you can stop after the first user is created).
3. Run `restore.cmd` from a command window with the file as its argument: `restore.cmd C:\Users\me\Desktop\SARA-backup-....sarabackup`. It shows what will be replaced, asks you to type the company name or `RESTORE`, stops SARA, replaces the database and stored files with the backup's, and starts SARA again. Sign in with the users from the old install; the first user you created on the laptop is replaced.
4. A backup made by an older SARA is brought up to date during the restore. A backup made by a newer SARA is refused: update the laptop first.

## Backups and where files live

The nightly task runs `backup.cmd`, which writes a `.sarabackup` file into `data\backups` and keeps the newest 14. A backup on the same laptop does not survive a lost laptop: copy the newest file to a USB drive or a network folder now and then. Stored files (workbooks, returns, logo) are in `data\media`; the server log is `logs\server.log` (the last 5 are kept). See the Backups page for the commands, the settings and the Setup, Backups screen.

## Updating

Run `update.cmd` with the new app folder or the new zip: `update.cmd D:\SARA-windows-0.4.0.zip`. It takes a backup first (if that fails the update stops), stops SARA, replaces `app`, installs the packages (from the `wheels` folder when the zip has one), migrates the database and starts SARA. If a step fails the old `app` folder is put back and the message says so; if the database migration had started, restore the backup it just took.

## Checking the install

`doctor.cmd` prints one line per check: `OK`, or `FIX` with what to do. It checks Python, the database, migrations, the PostgreSQL tools, the media and backup folders, the age of the newest backup (over 2 days is a warning), free disk space (under 2 GB is a warning) and the scheduled task.

## If it will not start

1. Run `doctor.cmd` first; the first `FIX` line is usually the cause.
2. Open `logs\server.log` and `logs\server.log.err`.
3. PostgreSQL not running: open Services, start `postgresql-x64-16`.
4. Port 8100 in use by another program: close it, or run `stop.cmd`, then start SARA again.
5. The Start menu shortcut does nothing after moving the folder: run `install.cmd` again from the new place; it keeps the existing database and settings.
6. `pg_dump` or `pg_restore` not found: set `SARA_PG_BIN` in `sara.env` to the PostgreSQL `bin` folder.

## The settings file

`sara.env` holds `KEY=VALUE` lines (blank lines and lines starting with `#` are ignored; a real environment variable of the same name wins). Its location is given by `SARA_ENV_FILE`, which the scripts set. `SARA_LOCAL=1` makes a local single-user install serve stored files (to signed-in users only) when `DEBUG=0`; the server is bound to 127.0.0.1 only. The backup settings are listed on the Backups page.
