# Stop the SARA server started by start.ps1.
. (Join-Path $PSScriptRoot 'common.ps1')
Use-SaraEnv
Stop-Sara
Write-Host 'SARA stopped.'
