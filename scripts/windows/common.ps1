# Shared by the SARA scripts (dot-sourced). Layout: <InstallDir>\app, venv, data, logs, sara.env.
$ErrorActionPreference = 'Stop'

function Get-SaraRoot {
    if ($env:SARA_HOME) { return $env:SARA_HOME }
    # scripts live in <InstallDir>\app\scripts\windows
    return (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
}

function Use-SaraEnv {
    $root = Get-SaraRoot
    $env:SARA_ENV_FILE = Join-Path $root 'sara.env'
    $script:Root = $root
    $script:App = Join-Path $root 'app'
    $script:Python = Join-Path $root 'venv\Scripts\python.exe'
    $script:Port = 8100
}

function Invoke-Manage {
    # Run manage.py with the install's venv; stop on a non-zero exit code.
    Push-Location $script:App
    try {
        & $script:Python manage.py @args
        if ($LASTEXITCODE -ne 0) { throw "manage.py $($args -join ' ') failed (exit $LASTEXITCODE)" }
    } finally { Pop-Location }
}

function Test-SaraUp {
    $c = New-Object System.Net.Sockets.TcpClient
    try { $c.Connect('127.0.0.1', $script:Port); return $true } catch { return $false } finally { $c.Close() }
}

function Stop-Sara {
    $pidFile = Join-Path $script:Root 'logs\server.pid'
    if (Test-Path $pidFile) {
        $id = [int](Get-Content $pidFile)
        Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
        Remove-Item $pidFile -Force
    }
}
