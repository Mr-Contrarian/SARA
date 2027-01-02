# Back up now: runs sara_backup with the install's env file (used by the nightly task and the Start menu).
. (Join-Path $PSScriptRoot 'common.ps1')
Use-SaraEnv
Invoke-Manage sara_backup
