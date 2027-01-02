# Restore a .sarabackup file: stops the server, runs sara_restore, starts the server again.
param([Parameter(Mandatory = $true)][string]$File)
. (Join-Path $PSScriptRoot 'common.ps1')
Use-SaraEnv
$File = (Resolve-Path $File).Path
Stop-Sara
try {
    Invoke-Manage sara_restore $File
} finally {
    & (Join-Path $PSScriptRoot 'start.ps1')
}
