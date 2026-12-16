# ===================================================================
# Installs the wallpaper client on an instrument PC.  RUN AS ADMINISTRATOR.
#
#   C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File C:\path\to\install_client.ps1 -ServerUrl http://wallpaper-server:8080 -InstrumentId confocal-1
#
# Options:
#   -Dual               two monitors: uses wallpaper_<id>_dual.png in span mode
#   -IntervalMinutes 5  how often the wallpaper is checked
#   -InstallDir         default C:\Wallpaper
#
# Creates the scheduled task "Facility_Wallpaper_Client" that runs in the
# session of EVERY user who logs on (group BUILTIN\Users), at logon and
# every few minutes. Users need no admin rights.
# Windows 7 / PowerShell 2: falls back to schtasks.exe for the current user.
# ===================================================================
param(
    [Parameter(Mandatory = $true)][string]$ServerUrl,
    [Parameter(Mandatory = $true)][string]$InstrumentId,
    [switch]$Dual,
    [int]$IntervalMinutes = 5,
    [string]$InstallDir = 'C:\Wallpaper'
)

$ErrorActionPreference = 'Stop'
$taskName = 'Facility_Wallpaper_Client'
$srcDir = Split-Path -Parent $MyInvocation.MyCommand.Path

New-Item -ItemType Directory -Force -Path $InstallDir, "$InstallDir\cache", "$InstallDir\logs" | Out-Null
Copy-Item (Join-Path $srcDir 'wallpaper_client.ps1') $InstallDir -Force
Copy-Item (Join-Path $srcDir 'run_client_hidden.vbs') $InstallDir -Force

$dualText = 'false'
if ($Dual) { $dualText = 'true' }
@(
    "ServerUrl=$($ServerUrl.TrimEnd('/'))",
    "InstrumentId=$InstrumentId",
    "Dual=$dualText"
) | Set-Content (Join-Path $InstallDir 'client.cfg') -Encoding ASCII
Write-Host "[OK] Files copied to $InstallDir" -ForegroundColor Green

# Users may read the scripts and write cache/logs (each user writes own log file)
& icacls.exe $InstallDir /grant '*S-1-5-32-545:(OI)(CI)RX' /Q | Out-Null
& icacls.exe "$InstallDir\cache" /grant '*S-1-5-32-545:(OI)(CI)M' /Q | Out-Null
& icacls.exe "$InstallDir\logs" /grant '*S-1-5-32-545:(OI)(CI)M' /Q | Out-Null

$vbs = Join-Path $InstallDir 'run_client_hidden.vbs'

if ($PSVersionTable.PSVersion.Major -ge 3 -and (Get-Command Register-ScheduledTask -ErrorAction SilentlyContinue)) {
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    }
    $logon = New-ScheduledTaskTrigger -AtLogOn
    $repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
        -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
        -RepetitionDuration (New-TimeSpan -Days 9999)
    $action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\wscript.exe" -Argument ('"' + $vbs + '"') -WorkingDirectory $InstallDir
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -MultipleInstances Parallel -Hidden
    # Well-known SID of BUILTIN\Users: runs in each logged-on user's session
    $principal = New-ScheduledTaskPrincipal -GroupId 'S-1-5-32-545' -RunLevel Limited
    Register-ScheduledTask -TaskName $taskName -Trigger @($logon, $repeat) -Action $action `
        -Settings $settings -Principal $principal -Description 'Dynamic facility wallpaper client' | Out-Null
    Write-Host "[OK] Task ${taskName}: at logon + every $IntervalMinutes min, for all users" -ForegroundColor Green
} else {
    schtasks /delete /tn $taskName /f 2>$null | Out-Null
    schtasks /create /tn $taskName /tr ('wscript.exe \"' + $vbs + '\"') /sc minute /mo $IntervalMinutes /f | Out-Null
    schtasks /create /tn ($taskName + '_Logon') /tr ('wscript.exe \"' + $vbs + '\"') /sc onlogon /f | Out-Null
    Write-Host "[OK] Task $taskName created with schtasks.exe (runs as the installing user)" -ForegroundColor Yellow
}

Write-Host ''
Write-Host "Test now:  schtasks /run /tn $taskName" -ForegroundColor Cyan
Write-Host "Log:       $InstallDir\logs\client_<user>.log" -ForegroundColor Cyan
Write-Host "Remove:    schtasks /delete /tn $taskName /f" -ForegroundColor Cyan
