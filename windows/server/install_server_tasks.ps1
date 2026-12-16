# ===================================================================
# Creates the scheduled tasks on the machine that generates wallpapers.
# RUN AS ADMINISTRATOR.
#
#   C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File C:\facility-wallpaper\windows\server\install_server_tasks.ps1
#
# Tasks (all run as SYSTEM, no user needs to be logged on):
#   Facility_Wallpaper_Generator   every -GeneratorMinutes (default 2)
#   Facility_Wallpaper_HTTP        at boot, serves output_dir on the port in settings.yaml
#   Facility_Wallpaper_Monitor     every minute, only with -WithProcessMonitor
#                                  (shared analysis server wallpaper)
#
# Options:
#   -Python 'C:\Program Files\Python312\python.exe'   (default: python found in PATH)
#   -FirewallSubnet '10.0.12.0/24'                    open the HTTP port for this subnet only
#   -HttpPort 8080
# ===================================================================
param(
    [string]$Python = '',
    [int]$GeneratorMinutes = 2,
    [switch]$WithProcessMonitor,
    [string]$FirewallSubnet = '',
    [int]$HttpPort = 8080
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) '..\..')).Path

if (-not $Python) {
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $cmd) { throw 'python.exe not found in PATH - pass -Python <full path to python.exe>' }
    $Python = $cmd.Source
}
if ($Python -like "$env:USERPROFILE*" -or $Python -like '*\WindowsApps\*') {
    Write-Host "[WARN] $Python is a per-user install; SYSTEM may not be able to run it." -ForegroundColor Yellow
    Write-Host '       Install Python "for all users" (e.g. C:\Program Files\Python3xx) and pass -Python.' -ForegroundColor Yellow
}
if (-not (Test-Path (Join-Path $repo 'config\settings.yaml'))) {
    Write-Host "[WARN] $repo\config\settings.yaml not found - copy settings.example.yaml first." -ForegroundColor Yellow
}
Write-Host "[OK] Repository: $repo" -ForegroundColor Green
Write-Host "[OK] Python:     $Python" -ForegroundColor Green

$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest

function Register-Task($name, $trigger, $exe, $arguments, $limit, $description) {
    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
    }
    $action = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $repo
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -StartWhenAvailable -ExecutionTimeLimit $limit -MultipleInstances IgnoreNew `
        -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $name -Trigger $trigger -Action $action -Settings $settings `
        -Principal $principal -Description $description | Out-Null
    Write-Host "[OK] Task $name" -ForegroundColor Green
}

function Repeat-Trigger($minutes) {
    New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
        -RepetitionInterval (New-TimeSpan -Minutes $minutes) -RepetitionDuration (New-TimeSpan -Days 9999)
}

Register-Task 'Facility_Wallpaper_Generator' (Repeat-Trigger $GeneratorMinutes) $Python `
    ('"' + (Join-Path $repo 'server\generate.py') + '"') (New-TimeSpan -Minutes 3) `
    'Renders the dynamic facility wallpapers'

Register-Task 'Facility_Wallpaper_HTTP' (New-ScheduledTaskTrigger -AtStartup) $Python `
    ('"' + (Join-Path $repo 'server\http_server.py') + '"') ([TimeSpan]::Zero) `
    'Serves the generated wallpapers to instrument PCs'

if ($WithProcessMonitor) {
    $ps = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $monitor = Join-Path $repo 'windows\server\monitor_processes.ps1'
    Register-Task 'Facility_Wallpaper_Monitor' (Repeat-Trigger 1) $ps `
        ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $monitor + '"') (New-TimeSpan -Minutes 1) `
        'Records running licensed software and system load for the server wallpaper'
}

if ($FirewallSubnet) {
    $rule = 'Facility Wallpaper HTTP'
    Get-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalPort $HttpPort `
        -RemoteAddress $FirewallSubnet -Action Allow | Out-Null
    Write-Host "[OK] Firewall: TCP $HttpPort open for $FirewallSubnet" -ForegroundColor Green
}

Write-Host ''
Write-Host 'Start now:  schtasks /run /tn Facility_Wallpaper_HTTP' -ForegroundColor Cyan
Write-Host '            schtasks /run /tn Facility_Wallpaper_Generator' -ForegroundColor Cyan
Write-Host "Log:        $repo\logs\generator.log" -ForegroundColor Cyan
Write-Host "Test:       http://localhost:$HttpPort/wallpaper_<id>.png" -ForegroundColor Cyan
