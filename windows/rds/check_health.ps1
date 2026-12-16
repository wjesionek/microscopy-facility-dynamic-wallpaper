# ===================================================================
# Health check for the generator + multi-user refresher setup.
# Run from an elevated PowerShell prompt on the server:
#
#   C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File C:\facility-wallpaper\windows\rds\check_health.ps1
#
# Options: -InstallDir C:\Wallpaper  -OutputDir <generator output>  -HttpPort 8080  -ServerImage wallpaper_server.png
#          -OutputDir defaults to paths.output_dir from config\settings.yaml, else <repo>\output
# ===================================================================
param(
    [string]$InstallDir = 'C:\Wallpaper',
    [string]$OutputDir = '',
    [int]$HttpPort = 8080,
    [string]$ServerImage = 'wallpaper_server.png',
    [int]$MaxAgeMinutes = 5
)

$repo = (Resolve-Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) '..\..')).Path
$current = Join-Path $InstallDir 'cache\current.png'
$settingsFile = Join-Path $repo 'config\settings.yaml'

# Generator output folder: parameter > settings.yaml (paths.output_dir) > <repo>\output
if (-not $OutputDir -and (Test-Path $settingsFile)) {
    $line = Select-String -Path $settingsFile -Pattern '^\s+output_dir:\s*[''"]?([^''"#]+?)[''"]?\s*(#.*)?$' | Select-Object -First 1
    if ($line) { $OutputDir = $line.Matches[0].Groups[1].Value.Trim() }
}
if (-not $OutputDir) { $OutputDir = 'output' }
if (-not [System.IO.Path]::IsPathRooted($OutputDir)) { $OutputDir = Join-Path $repo $OutputDir }
$script:pass = 0; $script:fail = 0; $script:warn = 0

function Check([bool]$ok, [string]$good, [string]$bad, [switch]$WarnOnly) {
    if ($ok) { Write-Host "[PASS] $good" -ForegroundColor Green; $script:pass++ }
    elseif ($WarnOnly) { Write-Host "[WARN] $bad" -ForegroundColor Yellow; $script:warn++ }
    else { Write-Host "[FAIL] $bad" -ForegroundColor Red; $script:fail++ }
}

function Age($path) { ((Get-Date) - (Get-Item $path).LastWriteTime).TotalMinutes }

Write-Host "=== Wallpaper health check $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" -ForegroundColor Cyan

Write-Host "`n--- Files ---" -ForegroundColor Cyan
Check (Test-Path $settingsFile) 'config\settings.yaml present' 'config\settings.yaml MISSING'
Check (Test-Path (Join-Path $InstallDir 'wallpaper_refresh.ps1')) "Refresher in $InstallDir" "wallpaper_refresh.ps1 missing in $InstallDir - run install_refresher.ps1"
$vbsPath = Join-Path $InstallDir 'run_refresh_hidden.vbs'
$refreshPath = Join-Path $InstallDir 'wallpaper_refresh.ps1'
Check (Test-Path $vbsPath) 'VBS launcher present' 'run_refresh_hidden.vbs missing'
if (Test-Path $vbsPath) {
    # The launcher must start the refresher from its own folder (not an old copy elsewhere)
    $vbs = Get-Content $vbsPath -Raw
    Check ($vbs -match 'wallpaper_refresh\.ps1' -and ($vbs -match 'ScriptFullName' -or $vbs -match [regex]::Escape($refreshPath))) `
        "VBS launcher starts $refreshPath" "VBS launcher does not point to $refreshPath - reinstall the refresher"
}
if (Test-Path $refreshPath) {
    $rf = Get-Content $refreshPath -Raw
    Check ($rf -match [regex]::Escape('cache\current.png')) 'Refresher reads cache\current.png' `
        'Refresher reads another file - reinstall the refresher'
}

$out = Join-Path $OutputDir $ServerImage
if (Test-Path $out) {
    $a = Age $out
    Check ($a -lt $MaxAgeMinutes) ("Generator output fresh ({0:N1} min): $out" -f $a) ("Generator output STALE ({0:N1} min): $out - see logs\generator.log" -f $a)
} else { Check $false '' "$out not found (wrong -OutputDir or generator not running)" }

if (Test-Path $current) {
    $a = Age $current
    Check ($a -lt $MaxAgeMinutes) ("current.png fresh ({0:N1} min)" -f $a) ("current.png STALE ({0:N1} min) - check publish.copies in settings.yaml" -f $a)
} else { Check $false '' "$current missing - add it to settings.yaml -> publish.copies" }

Write-Host "`n--- Scheduled tasks ---" -ForegroundColor Cyan
foreach ($name in 'Facility_Wallpaper_Generator', 'Facility_Wallpaper_HTTP', 'Facility_Wallpaper_Refresher', 'Facility_Wallpaper_Monitor') {
    $t = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if (-not $t) {
        Check $false '' "Task $name does not exist" -WarnOnly:($name -eq 'Facility_Wallpaper_Monitor')
        continue
    }
    $info = $t | Get-ScheduledTaskInfo
    if ($name -eq 'Facility_Wallpaper_HTTP') {
        Check ($t.State -eq 'Running') "$name running" "$name is $($t.State) - schtasks /run /tn $name"
        $boot = @($t.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskBootTrigger' }).Count -ge 1
        Check $boot "$name starts at boot" "$name has no boot trigger - it will not survive a reboot"
    } else {
        Check ($null -ne $info.NextRunTime) "$name next run $($info.NextRunTime)" "$name has no next run time - reinstall"
    }
    # 267009 = currently running, 267045 = never run yet
    Check ($info.LastTaskResult -in 0, 267009, 267045) "$name last result $($info.LastTaskResult)" ("{0} last result 0x{1:X}" -f $name, $info.LastTaskResult)
    if ($name -eq 'Facility_Wallpaper_Refresher') {
        Check ($t.Principal.GroupId -match '545|Users') 'Refresher runs for BUILTIN\Users' "Refresher principal is '$($t.Principal.GroupId)'"
        Check ($t.Settings.MultipleInstances -eq 'Parallel') 'Refresher MultipleInstances = Parallel' 'Refresher must use MultipleInstances Parallel (one per session)'
    }
}

Write-Host "`n--- GPO / permissions ---" -ForegroundColor Cyan
$pol = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\System' -Name Wallpaper -ErrorAction SilentlyContinue).Wallpaper
Check ($pol -eq $current) "GPO wallpaper = $pol" "GPO wallpaper = '$pol' (expected $current)" -WarnOnly
$acl = icacls $InstallDir 2>$null | Out-String
Check ($acl -match 'S-1-5-32-545|BUILTIN\\Users|Users') "Users can read $InstallDir" "Users cannot read $InstallDir"
# Users (by name in any language or by SID) must not have Full / Modify / Write on the repository
$usersName = ([System.Security.Principal.SecurityIdentifier]'S-1-5-32-545').Translate([System.Security.Principal.NTAccount]).Value
$aclRepo = icacls $repo 2>$null | Out-String
$writable = ($aclRepo -split "`r?`n") | Where-Object {
    ($_ -match [regex]::Escape($usersName) -or $_ -match 'S-1-5-32-545') -and $_ -match '\((F|M|W)\)'
}
Check (-not $writable) "Users cannot modify $repo" "Users may be able to modify ${repo}: $($writable -join ' ')" -WarnOnly

Write-Host "`n--- Refresh activity in user sessions (10 min) ---" -ForegroundColor Cyan
$logs = Get-ChildItem 'C:\Users\*\AppData\Local\FacilityWallpaper\wallpaper_refresh_*.log' -ErrorAction SilentlyContinue
$recent = @($logs | Where-Object { $_.LastWriteTime -gt (Get-Date).AddMinutes(-10) })
foreach ($l in $logs) { Write-Host ("  {0}" -f (Get-Content $l.FullName -Tail 1)) -ForegroundColor DarkGray }
Check ($recent.Count -ge 1) "$($recent.Count) session log(s) updated recently" 'No session refreshed in the last 10 min (normal if the image did not change)' -WarnOnly

Write-Host "`n--- HTTP ---" -ForegroundColor Cyan
try {
    $r = Invoke-WebRequest -Uri "http://localhost:$HttpPort/$ServerImage" -Method Head -UseBasicParsing -TimeoutSec 5
    Check ($r.StatusCode -eq 200) "HTTP server answers on port $HttpPort" "HTTP status $($r.StatusCode)"
} catch { Check $false '' "HTTP server not answering on port $HttpPort ($($_.Exception.Message))" }

$color = 'Green'; if ($fail) { $color = 'Red' } elseif ($warn) { $color = 'Yellow' }
Write-Host ("`nRESULT: {0} passed, {1} warnings, {2} failed" -f $pass, $warn, $fail) -ForegroundColor $color
