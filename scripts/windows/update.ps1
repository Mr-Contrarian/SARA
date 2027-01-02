# Update SARA from a new app folder or zip: backup first, stop, replace app, pip install, migrate, collectstatic, start.
# On failure the old app folder is put back.
param([Parameter(Mandatory = $true)][string]$Source)
. (Join-Path $PSScriptRoot 'common.ps1')
Use-SaraEnv

$work = Join-Path $env:TEMP ("sara-update-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $work | Out-Null
try {
    $Source = (Resolve-Path $Source).Path
    if ($Source.ToLower().EndsWith('.zip')) {
        Expand-Archive -Path $Source -DestinationPath $work -Force
        $new = $work
        if (-not (Test-Path (Join-Path $new 'manage.py'))) { $new = (Get-ChildItem $work -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'manage.py') } | Select-Object -First 1).FullName }
    } else { $new = $Source }
    if (-not $new -or -not (Test-Path (Join-Path $new 'manage.py'))) { throw 'That is not a SARA app folder or zip (no manage.py).' }

    Invoke-Manage sara_backup            # a failed backup stops the update here
    Stop-Sara
    $old = "$App.old"
    if (Test-Path $old) { Remove-Item $old -Recurse -Force }
    Move-Item $App $old
    try {
        robocopy $new $App /E /XD .git .venv media out __pycache__ wheels /NFL /NDL /NJH /NJS | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "Copying the new app failed (robocopy exit $LASTEXITCODE)." }
        $wheels = Join-Path $new 'wheels'
        if (Test-Path $wheels) { & $Python -m pip install --no-index --find-links $wheels -r (Join-Path $App 'requirements.txt') }
        else { & $Python -m pip install -r (Join-Path $App 'requirements.txt') }
        if ($LASTEXITCODE -ne 0) { throw 'pip install failed.' }
        Invoke-Manage migrate --noinput
        Invoke-Manage collectstatic --noinput
        Remove-Item $old -Recurse -Force
        Write-Host 'SARA updated.'
    } catch {
        Write-Host "Update failed: $_"
        if (Test-Path $App) { Remove-Item $App -Recurse -Force }
        Move-Item $old $App
        Write-Host 'The previous app folder was put back. If the migration had started, restore the backup just taken with restore.cmd.'
        throw
    }
} finally {
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
    & (Join-Path $PSScriptRoot 'start.ps1')
}
