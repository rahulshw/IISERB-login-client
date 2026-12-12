<#
.SYNOPSIS
    Makes Windows log in to the IISERB portal at startup and log out at shutdown.

.DESCRIPTION
    Registers two scheduled tasks:
      "IISERB Login"   starts login.py when the computer starts and keeps it running.
      "IISERB Logout"  runs "login.py --logout" when Windows begins to shut down or restart.

    Run from PowerShell opened with "Run as administrator":
      powershell -ExecutionPolicy Bypass -File .\windows\setup-windows.ps1
      powershell -ExecutionPolicy Bypass -File .\windows\setup-windows.ps1 -Uninstall

    The logout task is best effort: Windows may finish shutting down before it runs.
    windows\README.md describes a more reliable shutdown script for Windows Pro.
#>
param(
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

$LoginTask  = 'IISERB Login'
$LogoutTask = 'IISERB Logout'
$RepoDir    = Split-Path -Parent $PSScriptRoot      # login.py lives one level up
$LoginPy    = Join-Path $RepoDir 'login.py'

$identity  = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error 'Open PowerShell with "Run as administrator" and run this script again.'
}

if ($Uninstall) {
    foreach ($name in $LoginTask, $LogoutTask) {
        if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
            Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
            Unregister-ScheduledTask -TaskName $name -Confirm:$false
            Write-Host "Removed task '$name'."
        }
    }
    Remove-Item (Join-Path $PSScriptRoot 'logout.cmd') -ErrorAction SilentlyContinue
    Write-Host 'Done. The current login session is left as it is.'
    exit 0
}

# ---- checks ----------------------------------------------------------------

if (-not (Test-Path $LoginPy)) {
    Write-Error "login.py was not found in $RepoDir."
}
if (-not (Test-Path (Join-Path $RepoDir 'credentials.yaml'))) {
    Write-Error "credentials.yaml was not found in $RepoDir. Copy credentials.example.yaml and fill it in."
}
if (Select-String -Path (Join-Path $RepoDir 'credentials.yaml') -Pattern '^\s*interface\s*:' -Quiet) {
    Write-Error 'Remove the "interface:" line from credentials.yaml. Choosing an interface only works on Linux.'
}

$python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $python) {
    Write-Error 'python.exe was not found. Install Python from python.org and tick "Add python.exe to PATH".'
}
if ($python -like '*WindowsApps*') {
    Write-Error 'Only the Microsoft Store shortcut for Python was found. Install Python from python.org instead.'
}
& $python -c 'import requests, yaml'
if ($LASTEXITCODE -ne 0) {
    Write-Error "Python packages are missing. Run: `"$python`" -m pip install -r `"$RepoDir\requirements.txt`""
}

# pythonw.exe runs without opening a console window
$pythonw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { $pythonw = $python }

# ---- the account the tasks run as --------------------------------------------

Write-Host 'The tasks run under your Windows account, so they work before anyone signs in.'
$cred = Get-Credential -UserName "$env:USERDOMAIN\$env:USERNAME" -Message 'Windows password for the scheduled tasks'
if (-not $cred) { Write-Error 'No password given.' }
$user     = $cred.UserName
$password = $cred.GetNetworkCredential().Password

# ---- login at startup ---------------------------------------------------------

$action   = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$LoginPy`"" -WorkingDirectory $RepoDir
$trigger  = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $LoginTask -Action $action -Trigger $trigger -Settings $settings `
    -User $user -Password $password -RunLevel Limited -Force | Out-Null
Write-Host "Registered task '$LoginTask' (runs at startup)."

# ---- logout at shutdown ---------------------------------------------------------

$logoutCmd = Join-Path $PSScriptRoot 'logout.cmd'
Set-Content -Path $logoutCmd -Encoding ASCII -Value @(
    '@echo off',
    'rem Created by setup-windows.ps1. Logs out of the IISERB portal.',
    "`"$python`" `"$LoginPy`" --logout"
)

# Event 1074 is written to the System log when a shutdown or restart is requested.
$query = "*[System[Provider[@Name='User32'] and EventID=1074]]"
schtasks.exe /Create /F /TN $LogoutTask /SC ONEVENT /EC System /MO $query `
    /TR "`"$logoutCmd`"" /RU $user /RP $password | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Could not register '$LogoutTask'. Login at startup still works."
} else {
    Write-Host "Registered task '$LogoutTask' (runs when Windows shuts down or restarts)."
}

# ---- start now ----------------------------------------------------------------

Start-ScheduledTask -TaskName $LoginTask
Start-Sleep -Seconds 5
$state = (Get-ScheduledTask -TaskName $LoginTask).State
Write-Host "Task '$LoginTask' is now: $state"
Write-Host ''
Write-Host "Check the connection with:  `"$python`" `"$LoginPy`" --status"
Write-Host "Remove everything with:     powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Uninstall"
