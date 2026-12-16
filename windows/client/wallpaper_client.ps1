# ===================================================================
# Dynamic wallpaper - instrument PC client
#
# Downloads wallpaper_<id>.png from the wallpaper server and sets it as
# the desktop wallpaper of the user who is logged on. Started by a
# scheduled task (see install_client.ps1) every few minutes.
#
# Settings come from client.cfg next to this script:
#     ServerUrl=http://wallpaper-server.example.org:8080
#     InstrumentId=confocal-1
#     Dual=false
#
# Compatible with Windows 7 / PowerShell 2.0 and newer.
# ===================================================================

$baseDir  = Split-Path -Parent $MyInvocation.MyCommand.Path
$cfgFile  = Join-Path $baseDir 'client.cfg'
$cacheDir = Join-Path $baseDir 'cache'
$logDir   = Join-Path $baseDir 'logs'
$logFile  = Join-Path $logDir ('client_' + $env:USERNAME + '.log')
$file1    = Join-Path $cacheDir 'wallpaper_1.png'
$file2    = Join-Path $cacheDir 'wallpaper_2.png'

function Write-Log([string]$msg) {
    try {
        if (!(Test-Path $logDir)) { New-Item -ItemType Directory -Force -Path $logDir | Out-Null }
        if ((Test-Path $logFile) -and ((Get-Item $logFile).Length -gt 524288)) {
            Get-Content $logFile | Select-Object -Last 500 | Set-Content $logFile
        }
        Add-Content -Path $logFile -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] ' + $msg)
    } catch {}
}

# --- read client.cfg (key=value) ---
$cfg = @{}
if (Test-Path $cfgFile) {
    foreach ($line in Get-Content $cfgFile) {
        if ($line -match '^\s*([^#=]+?)\s*=\s*(.*?)\s*$') { $cfg[$matches[1]] = $matches[2] }
    }
}
$serverUrl    = ('' + $cfg['ServerUrl']).TrimEnd('/')
$instrumentId = '' + $cfg['InstrumentId']
$dual         = ('' + $cfg['Dual']) -eq 'true'
if (!$serverUrl -or !$instrumentId) {
    Write-Log "ERROR: ServerUrl / InstrumentId missing in $cfgFile"
    exit 1
}

$name = 'wallpaper_' + $instrumentId
if ($dual) { $name += '_dual' }
$url = $serverUrl + '/' + $name + '.png'

# Alternate between two files: Windows only redraws when the path changes
# or the file differs, and the current file may be locked by Explorer.
$current = ''
try { $current = (Get-ItemProperty 'HKCU:\Control Panel\Desktop' -Name Wallpaper).Wallpaper } catch {}
if ($current -eq $file1) { $target = $file2; $old = $file1 } else { $target = $file1; $old = $file2 }

if (!(Test-Path $cacheDir)) { New-Item -ItemType Directory -Force -Path $cacheDir | Out-Null }
$tmp = $target + '.download'

try {
    $wc = New-Object System.Net.WebClient
    $wc.Headers.Add('User-Agent', 'facility-wallpaper-client')
    $wc.DownloadFile($url, $tmp)
} catch {
    Write-Log "ERROR: download failed $url - $($_.Exception.Message)"
    exit 2
}

# Sanity check: a real PNG, not an error page or a truncated file
$bytes = [System.IO.File]::ReadAllBytes($tmp)
$isPng = ($bytes.Length -gt 1000) -and ($bytes[0] -eq 0x89) -and ($bytes[1] -eq 0x50) -and ($bytes[2] -eq 0x4E) -and ($bytes[3] -eq 0x47)
if (!$isPng) {
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
    Write-Log "ERROR: downloaded file is not a PNG ($($bytes.Length) bytes)"
    exit 3
}

# Skip if identical to what is shown already
if ((Test-Path $current) -and ((Get-Item $current).Length -eq $bytes.Length)) {
    $same = $true
    $curBytes = [System.IO.File]::ReadAllBytes($current)
    for ($i = 0; $i -lt $bytes.Length; $i += 4099) { if ($curBytes[$i] -ne $bytes[$i]) { $same = $false; break } }
    if ($same -and ($curBytes[$bytes.Length - 1] -eq $bytes[$bytes.Length - 1])) {
        Remove-Item $tmp -Force -ErrorAction SilentlyContinue
        exit 0
    }
}

Move-Item -Path $tmp -Destination $target -Force

Set-ItemProperty 'HKCU:\Control Panel\Desktop' -Name Wallpaper -Value $target
Set-ItemProperty 'HKCU:\Control Panel\Desktop' -Name TileWallpaper -Value '0'
if ($dual) { $style = '22' } else { $style = '10' }    # 22 = span, 10 = fill
Set-ItemProperty 'HKCU:\Control Panel\Desktop' -Name WallpaperStyle -Value $style

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class FacilityWallpaper {
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int SystemParametersInfo(int uAction, int uParam, string lpvParam, int fuWinIni);
}
"@ -ErrorAction SilentlyContinue
[FacilityWallpaper]::SystemParametersInfo(0x0014, 0, $target, 0x03) | Out-Null

Remove-Item $old -Force -ErrorAction SilentlyContinue
Write-Log "Wallpaper updated from $url"
exit 0
