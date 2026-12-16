# ===================================================================
# Wallpaper refresher for a multi-user server (RDS / several RDP users)
#
# Runs in EVERY logged-on user's session (scheduled task on the group
# BUILTIN\Users, see install_refresher.ps1). When cache\current.png has
# changed since this session last applied it, it asks Windows to redraw
# the wallpaper. A per-session stamp keeps it cheap when nothing changed.
#
# Users need only READ access to this folder - no code they can change,
# no access to the generator's folder.
# ===================================================================

$baseDir     = Split-Path -Parent $MyInvocation.MyCommand.Path
$currentFile = Join-Path $baseDir 'cache\current.png'
$sessionId   = [Diagnostics.Process]::GetCurrentProcess().SessionId
$stateDir    = Join-Path $env:LOCALAPPDATA 'FacilityWallpaper'
$stampFile   = Join-Path $stateDir "wallpaper_stamp_$sessionId.txt"
$logFile     = Join-Path $stateDir "wallpaper_refresh_$sessionId.log"

function Write-Log {
    param(
        [Parameter(Mandatory)]
        [ValidateSet('INFO', 'WARN', 'ERROR')]
        [string]$Level,

        [Parameter(Mandatory)]
        [string]$Message
    )

    $entry = '[{0}] [{1}] [Session {2}] {3}' -f `
        (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $sessionId, $Message

    try {
        if (!(Test-Path -LiteralPath $stateDir)) {
            New-Item -ItemType Directory -Path $stateDir -Force -ErrorAction Stop | Out-Null
        }

        if (Test-Path -LiteralPath $logFile) {
            $logLength = (Get-Item -LiteralPath $logFile -ErrorAction Stop).Length
            if ($logLength -gt 524288) {
                $retainedLines = Get-Content -LiteralPath $logFile -Tail 500 -ErrorAction Stop
                $retainedLines |
                    Set-Content -LiteralPath $logFile -Encoding UTF8 -ErrorAction Stop
            }
        }

        Add-Content -LiteralPath $logFile -Value $entry -Encoding UTF8 -ErrorAction Stop
    } catch {
        # Logging must never prevent a wallpaper refresh.
    }
}

if (!(Test-Path -LiteralPath $currentFile -PathType Leaf)) {
    Write-Log -Level ERROR -Message "Wallpaper file is missing or inaccessible: $currentFile"
    exit 10
}

try {
    $fileInfo = Get-Item -LiteralPath $currentFile -ErrorAction Stop
    # Include size in the version so an unusual timestamp collision still causes a refresh.
    $fileVersion = '{0}:{1}' -f $fileInfo.LastWriteTimeUtc.Ticks, $fileInfo.Length
} catch {
    Write-Log -Level ERROR -Message "Cannot read wallpaper metadata: $($_.Exception.Message)"
    exit 11
}

# The GPO should own this value. Updating it here is only a self-heal for a stale
# per-user value; a wrongly configured GPO will overwrite it again at policy refresh.
$policyPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\System'
$desktopPath = 'HKCU:\Control Panel\Desktop'
$policyKeyExists = Test-Path -LiteralPath $policyPath
$policyWallpaper = $null
$desktopWallpaper = $null

try {
    $desktopWallpaper = (Get-ItemProperty -LiteralPath $desktopPath -Name Wallpaper -ErrorAction Stop).Wallpaper
} catch {
    Write-Log -Level WARN -Message "Could not read the desktop wallpaper path: $($_.Exception.Message)"
}

if ($policyKeyExists) {
    try {
        $policyWallpaper = (Get-ItemProperty -LiteralPath $policyPath -Name Wallpaper -ErrorAction Stop).Wallpaper
    } catch {
        Write-Log -Level WARN -Message "Could not read the per-user policy path: $($_.Exception.Message)"
    }
}

$pathsAreCurrent = ($desktopWallpaper -eq $currentFile) -and (
    !$policyKeyExists -or $policyWallpaper -eq $currentFile
)

# Skip only when both the file version and the user's configured paths are current.
# This lets the script repair a value reverted by a later Group Policy refresh.
if ($pathsAreCurrent -and (Test-Path -LiteralPath $stampFile)) {
    try {
        $lastVersion = (Get-Content -LiteralPath $stampFile -Raw -ErrorAction Stop).Trim()
        if ($lastVersion -eq $fileVersion) {
            exit 0
        }
    } catch {
        Write-Log -Level WARN -Message "Cannot read the session stamp; refresh will continue: $($_.Exception.Message)"
    }
}

try {
    if ($policyKeyExists) {
        if ($policyWallpaper -ne $currentFile) {
            Set-ItemProperty -LiteralPath $policyPath -Name Wallpaper -Value $currentFile -ErrorAction Stop
            Write-Log -Level WARN -Message "Corrected stale per-user policy path from '$policyWallpaper' to '$currentFile'. Verify the configured GPO."
        }
    }
} catch {
    Write-Log -Level WARN -Message "Could not update the per-user policy path: $($_.Exception.Message)"
}

try {
    Set-ItemProperty -LiteralPath $desktopPath -Name Wallpaper -Value $currentFile -ErrorAction Stop
    Set-ItemProperty -LiteralPath $desktopPath -Name WallpaperStyle -Value '10' -ErrorAction Stop
    Set-ItemProperty -LiteralPath $desktopPath -Name TileWallpaper -Value '0' -ErrorAction Stop
} catch {
    Write-Log -Level WARN -Message "Could not update one or more desktop registry values: $($_.Exception.Message)"
}

try {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;

public static class FacilityWallpaperNative {
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool SystemParametersInfo(
        int uAction,
        int uParam,
        string lpvParam,
        int fuWinIni
    );
}
"@ -ErrorAction SilentlyContinue

    $refreshed = [FacilityWallpaperNative]::SystemParametersInfo(
        0x0014,
        0,
        $currentFile,
        0x01 -bor 0x02
    )
} catch {
    Write-Log -Level ERROR -Message "Wallpaper refresh call failed: $($_.Exception.Message)"
    exit 20
}

if (!$refreshed) {
    $win32Error = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
    Write-Log -Level ERROR -Message "SystemParametersInfo returned failure. Win32 error: $win32Error"
    exit 21
}

# Record the version only after Windows confirms the refresh call succeeded.
try {
    if (!(Test-Path -LiteralPath $stateDir)) {
        New-Item -ItemType Directory -Path $stateDir -Force -ErrorAction Stop | Out-Null
    }
    Set-Content -LiteralPath $stampFile -Value $fileVersion -Encoding ASCII -ErrorAction Stop
} catch {
    Write-Log -Level ERROR -Message "Wallpaper was refreshed, but the session stamp could not be written: $($_.Exception.Message)"
    exit 30
}

Write-Log -Level INFO -Message "Wallpaper refreshed from $currentFile (version $fileVersion)."
exit 0
