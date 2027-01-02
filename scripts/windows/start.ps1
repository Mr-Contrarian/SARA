# Start SARA (hidden) if nothing listens on 8100, wait until it answers, open the browser.
. (Join-Path $PSScriptRoot 'common.ps1')
Use-SaraEnv
$logs = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null

if (-not (Test-SaraUp)) {
    # Rotate: server.log -> server.log.1 ... server.log.5 (keep 5 old logs)
    $log = Join-Path $logs 'server.log'
    if (Test-Path $log) {
        for ($i = 5; $i -ge 1; $i--) {
            $from = if ($i -eq 1) { $log } else { "$log.$($i - 1)" }
            if (Test-Path $from) { Move-Item -Force $from "$log.$i" }
        }
    }
    $p = Start-Process -FilePath $Python -WorkingDirectory $App -WindowStyle Hidden -PassThru `
        -ArgumentList 'manage.py', 'runserver', "127.0.0.1:$Port", '--noreload', '--insecure' `
        -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    $p.Id | Set-Content (Join-Path $logs 'server.pid')
    $deadline = (Get-Date).AddSeconds(60)
    while (-not (Test-SaraUp)) {
        if ((Get-Date) -gt $deadline) { throw "SARA did not start within 60 seconds. See $log and $log.err" }
        Start-Sleep -Milliseconds 500
    }
}
Start-Process "http://127.0.0.1:$Port/"
