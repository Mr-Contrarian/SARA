# Install SARA on this Windows 11 laptop. Run from the unpacked SARA folder (double-click install.cmd).
# -InstallDir: where SARA lives (default %LOCALAPPDATA%\SARA). -Wheels: a folder of wheels for an offline install.
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'SARA'),
    [string]$Wheels = ''
)
$ErrorActionPreference = 'Stop'
$Source = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

function Find-PgBin {
    $cmd = Get-Command psql.exe -ErrorAction SilentlyContinue
    if ($cmd) { return (Split-Path $cmd.Source) }
    $dirs = Get-ChildItem 'C:\Program Files\PostgreSQL' -Directory -ErrorAction SilentlyContinue | Sort-Object { [int]$_.Name } -Descending
    foreach ($d in $dirs) { if ([int]$d.Name -ge 16 -and (Test-Path (Join-Path $d.FullName 'bin\psql.exe'))) { return (Join-Path $d.FullName 'bin') } }
    return $null
}
function Test-Python { try { & py -3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,12) else 1)'; return ($LASTEXITCODE -eq 0) } catch { return $false } }
function Install-WithWinget($id, $page) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "$id is missing and winget is not available. Install it from $page and run install again." }
    winget install --id $id --exact --accept-package-agreements --accept-source-agreements
}
function New-Secret($n) { -join ((48..57) + (65..90) + (97..122) | Get-Random -Count $n | ForEach-Object { [char]$_ }) }

# 1. Python 3.12+ and PostgreSQL 16+
if (-not (Test-Python)) { Install-WithWinget 'Python.Python.3.12' 'https://www.python.org/downloads/windows/' }
if (-not (Test-Python)) { throw 'Python 3.12 or newer is still not found (py -3). Open a new window and run install again.' }
$PgBin = Find-PgBin
if (-not $PgBin) { Install-WithWinget 'PostgreSQL.PostgreSQL.16' 'https://www.postgresql.org/download/windows/'; $PgBin = Find-PgBin }
if (-not $PgBin) { throw 'PostgreSQL 16 or newer is still not found. Install it from https://www.postgresql.org/download/windows/ and run install again.' }

# 2. Copy the app, create the venv, install requirements
$App = Join-Path $InstallDir 'app'; $Venv = Join-Path $InstallDir 'venv'
$Data = Join-Path $InstallDir 'data'; $EnvFile = Join-Path $InstallDir 'sara.env'
New-Item -ItemType Directory -Force -Path $InstallDir, $Data, (Join-Path $Data 'media'), (Join-Path $Data 'backups'), (Join-Path $InstallDir 'logs') | Out-Null
if (Test-Path $App) { Remove-Item $App -Recurse -Force }
robocopy $Source $App /E /XD .git .venv media out dist __pycache__ /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Copying the app failed (robocopy exit $LASTEXITCODE)." }
if (-not (Test-Path (Join-Path $Venv 'Scripts\python.exe'))) { py -3 -m venv $Venv; if ($LASTEXITCODE -ne 0) { throw 'Creating the virtual environment failed.' } }
$Py = Join-Path $Venv 'Scripts\python.exe'
if ($Wheels) { & $Py -m pip install --no-index --find-links $Wheels -r (Join-Path $App 'requirements.txt') }
else { & $Py -m pip install -r (Join-Path $App 'requirements.txt') }
if ($LASTEXITCODE -ne 0) { throw 'pip install failed.' }

# 3. Database role and database (the superuser password is asked once and never saved)
if (-not (Test-Path $EnvFile)) {
    $secure = Read-Host 'PostgreSQL superuser (postgres) password' -AsSecureString
    $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    $dbPass = New-Secret 32
    $psql = Join-Path $PgBin 'psql.exe'
    & $psql -h 127.0.0.1 -U postgres -v ON_ERROR_STOP=1 -c "CREATE ROLE sara LOGIN PASSWORD '$dbPass'"
    if ($LASTEXITCODE -ne 0) { throw 'Creating the database role failed (wrong password, or role sara already exists).' }
    & $psql -h 127.0.0.1 -U postgres -v ON_ERROR_STOP=1 -c 'CREATE DATABASE sara OWNER sara'
    if ($LASTEXITCODE -ne 0) { throw 'Creating the database failed.' }
    Remove-Item Env:PGPASSWORD
    # 4. The env file, readable by this user only
    @(
        "DATABASE_URL=postgres://sara:$dbPass@127.0.0.1:5432/sara",
        "SECRET_KEY=$(New-Secret 64)",
        'DEBUG=0',
        'SARA_LOCAL=1',
        "SARA_MEDIA_ROOT=$Data\media",
        "SARA_BACKUP_DIR=$Data\backups",
        "SARA_PG_BIN=$PgBin"
    ) | Set-Content -Path $EnvFile -Encoding ASCII
    icacls $EnvFile /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null
}

# 5. migrate, collectstatic, first user
$env:SARA_ENV_FILE = $EnvFile
Push-Location $App
try {
    & $Py manage.py migrate --noinput; if ($LASTEXITCODE -ne 0) { throw 'migrate failed.' }
    & $Py manage.py collectstatic --noinput; if ($LASTEXITCODE -ne 0) { throw 'collectstatic failed.' }
    & $Py manage.py createsuperuser; if ($LASTEXITCODE -ne 0) { throw 'createsuperuser failed.' }
} finally { Pop-Location }

# 6. Nightly backup task (daily 12:30, run as soon as possible after a missed start, current user)
$action = New-ScheduledTaskAction -Execute (Join-Path $App 'scripts\windows\backup.cmd')
$trigger = New-ScheduledTaskTrigger -Daily -At '12:30'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable
Register-ScheduledTask -TaskName 'SARA nightly backup' -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null

# 7. Start menu shortcuts
$menu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
$shell = New-Object -ComObject WScript.Shell
foreach ($pair in @(@('SARA', 'start.cmd'), @('SARA backup now', 'backup.cmd'))) {
    $lnk = $shell.CreateShortcut((Join-Path $menu "$($pair[0]).lnk"))
    $lnk.TargetPath = Join-Path $App "scripts\windows\$($pair[1])"
    $lnk.WorkingDirectory = $InstallDir
    $lnk.Save()
}
[Environment]::SetEnvironmentVariable('SARA_HOME', $InstallDir, 'User')
Write-Host "SARA is installed in $InstallDir. Open SARA from the Start menu."
