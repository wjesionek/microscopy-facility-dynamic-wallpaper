# ===================================================================
# Installs the wallpaper refresher on a multi-user server (RDS / RDP).
# RUN AS ADMINISTRATOR.
#
#   C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File C:\facility-wallpaper\windows\rds\install_refresher.ps1
#
# Why this exists: a SYSTEM task cannot change the wallpaper inside other
# users' sessions, and Windows does not redraw a wallpaper just because the
# file changed. So:
#   1. the generator (SYSTEM) writes the PNG to its own folder, which users
#      cannot read, and copies it atomically to <InstallDir>\cache\current.png
#      (settings.yaml -> publish.copies);
#   2. a GPO "Desktop Wallpaper" points every user at that fixed path;
#   3. this task runs in each user's session (group BUILTIN\Users) at logon
#      and every few minutes and redraws the wallpaper when the file changed.
# Users only get read access to <InstallDir>; they cannot change the scripts.
# ===================================================================
param(
    [string]$InstallDir = 'C:\Wallpaper',
    [int]$IntervalMinutes = 2
)

$ErrorActionPreference = 'Stop'
$taskName = 'Facility_Wallpaper_Refresher'
$srcDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$wallpaperFile = Join-Path $InstallDir 'cache\current.png'

New-Item -ItemType Directory -Force -Path $InstallDir, (Join-Path $InstallDir 'cache') | Out-Null
Copy-Item (Join-Path $srcDir 'wallpaper_refresh.ps1') $InstallDir -Force
Copy-Item (Join-Path $srcDir 'run_refresh_hidden.vbs') $InstallDir -Force

# Read + traverse for BUILTIN\Users (S-1-5-32-545); inherited by files that the
# generator later moves into cache\ atomically. No write access for users.
& icacls.exe $InstallDir /grant '*S-1-5-32-545:(OI)(CI)RX' /Q | Out-Null
if ($LASTEXITCODE -ne 0) { throw "icacls failed on $InstallDir" }
Write-Host "[OK] Scripts in $InstallDir, users have read access" -ForegroundColor Green

if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
}

# Trigger 1: at logon, repeating while the user is signed in
$logon = New-ScheduledTaskTrigger -AtLogOn
$logon.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
    -RepetitionDuration (New-TimeSpan -Days 9999)).Repetition
# Trigger 2: time based - also reaches users who were signed in before installation
$timer = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
    -RepetitionDuration (New-TimeSpan -Days 9999)

$action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\wscript.exe" `
    -Argument ('"' + (Join-Path $InstallDir 'run_refresh_hidden.vbs') + '"') -WorkingDirectory $InstallDir

# Parallel: one instance per user session (IgnoreNew would refresh only one user)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 1) -MultipleInstances Parallel -Hidden

$principal = New-ScheduledTaskPrincipal -GroupId 'S-1-5-32-545' -RunLevel Limited

Register-ScheduledTask -TaskName $taskName -Trigger @($logon, $timer) -Action $action `
    -Settings $settings -Principal $principal `
    -Description 'Redraws the facility wallpaper in each signed-in user session' | Out-Null
Write-Host "[OK] Task $taskName for BUILTIN\Users (at logon + every $IntervalMinutes min)" -ForegroundColor Green

if (!(Test-Path $wallpaperFile)) {
    Write-Warning "$wallpaperFile does not exist yet - add it to settings.yaml -> publish.copies"
}

Write-Host ''
Write-Host 'Set this GPO (gpedit.msc or domain GPO):' -ForegroundColor Yellow
Write-Host '  User Configuration > Administrative Templates > Desktop > Desktop > Desktop Wallpaper' -ForegroundColor Yellow
Write-Host "  Wallpaper name: $wallpaperFile    Style: Fill" -ForegroundColor Yellow
Write-Host 'Then: gpupdate /force   (signed-in users must sign out and in once)' -ForegroundColor Cyan
Write-Host "Check: $env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File $srcDir\check_health.ps1" -ForegroundColor Cyan
