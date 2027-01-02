# Check this install: one line per check, OK or the fix.
. (Join-Path $PSScriptRoot 'common.ps1')
Use-SaraEnv
Invoke-Manage sara_doctor
