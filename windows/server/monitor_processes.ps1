# ===================================================================
# Process + load monitor for a shared analysis server (RDS / multi-user RDP)
#
# Writes two JSON files read by the wallpaper generator:
#   state\processes.json  which licensed programs run, and for whom
#   state\metrics.json    CPU / RAM / GPU, CPU and GPU averaged over ~2 min
#
# Configuration: config\process_monitor.json (see process_monitor.example.json)
# Runs as SYSTEM every minute (install_server_tasks.ps1 -WithProcessMonitor);
# SYSTEM / admin rights are needed to see the owner of other users' processes.
# User names are shown as the account's "Full name" when one is set.
# ===================================================================
param(
    [string]$ConfigFile = ''
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = (Resolve-Path (Join-Path $scriptDir '..\..')).Path
if (-not $ConfigFile) { $ConfigFile = Join-Path $repo 'config\process_monitor.json' }
$cfg = Get-Content $ConfigFile -Raw | ConvertFrom-Json

$stateDir = $cfg.state_dir
if (-not [System.IO.Path]::IsPathRooted($stateDir)) { $stateDir = Join-Path $scriptDir $stateDir }
New-Item -ItemType Directory -Force -Path $stateDir | Out-Null
$ignore = @($cfg.ignore_users)

function Write-JsonAtomic($obj, $path) {
    $tmp = $path + '.tmp'
    ($obj | ConvertTo-Json -Depth 5) | Set-Content -Path $tmp -Encoding UTF8
    Move-Item -Path $tmp -Destination $path -Force
}

# --- account name -> full name ---------------------------------------
$fullNames = @{}
try {
    Get-LocalUser -ErrorAction Stop | ForEach-Object { if ($_.FullName) { $fullNames[$_.Name] = $_.FullName } }
} catch {}

function Resolve-Name($account) {
    if ($fullNames.ContainsKey($account)) { return $fullNames[$account] }
    return $account
}

# --- processes ----------------------------------------------------------
$procState = @{}
$all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
foreach ($prop in $cfg.processes.PSObject.Properties) {
    $key = $prop.Name
    $exeNames = @($prop.Value | ForEach-Object { ($_ -replace '\.exe$', '') + '.exe' })
    $matching = @($all | Where-Object { $exeNames -contains $_.Name })
    $users = @()
    foreach ($p in $matching) {
        try {
            $owner = Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction Stop
            if ($owner.ReturnValue -eq 0 -and $ignore -notcontains $owner.User) {
                $n = Resolve-Name $owner.User
                if ($users -notcontains $n) { $users += $n }
            }
        } catch {}
    }
    $procState[$key] = @{ running = ($matching.Count -gt 0); users = $users }
    $status = 'stopped'
    if ($matching.Count -gt 0) { $status = 'RUNNING ' + ($users -join ', ') }
    Write-Host "[$(Get-Date -Format 'HH:mm:ss')] ${key}: $status"
}
Write-JsonAtomic @{ updated = (Get-Date -Format 's'); processes = $procState } (Join-Path $stateDir 'processes.json')

# --- metrics (CPU / GPU averaged over a sliding window) ---------------------
$samplesFile = Join-Path $stateDir 'metrics_samples.csv'
$window = [int]$cfg.metrics_window_seconds
if ($window -le 0) { $window = 120 }
$now = Get-Date

$cpu = 0
try { $cpu = [math]::Round((Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average, 0) } catch {}

$gpuName = ''; $gpu = 0; $gpuMem = 0; $gpuTotal = 0
try {
    $smi = & nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits 2>$null
    if ($smi) {
        $parts = @(($smi | Select-Object -First 1).Split(',') | ForEach-Object { $_.Trim() })
        if ($parts.Count -ge 4) {
            $gpuName = $parts[0]; $gpu = [double]$parts[1]; $gpuMem = [double]$parts[2]; $gpuTotal = [double]$parts[3]
        }
    }
} catch {}

Add-Content -Path $samplesFile -Value ("{0},{1},{2},{3}" -f $now.ToString('o'), $cpu, $gpu, $gpuMem)
$cutoff = $now.AddSeconds(-$window)
$keep = @(); $samples = @()
foreach ($line in Get-Content $samplesFile) {
    $c = $line.Split(',')
    if ($c.Count -lt 4) { continue }
    try {
        if ([DateTime]::Parse($c[0]) -gt $cutoff) {
            $keep += $line
            $samples += ,@([double]$c[1], [double]$c[2], [double]$c[3])
        }
    } catch {}
}
$keep | Set-Content $samplesFile

function Avg($i) {
    if ($samples.Count -eq 0) { return 0 }
    return [math]::Round(($samples | ForEach-Object { $_[$i] } | Measure-Object -Average).Average, 0)
}

$metrics = @{ updated = (Get-Date -Format 's'); cpu_percent = (Avg 0) }
try {
    $os = Get-CimInstance Win32_OperatingSystem
    $total = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
    $used = [math]::Round($total - $os.FreePhysicalMemory / 1MB, 1)
    $metrics.ram_total_gb = $total
    $metrics.ram_used_gb = $used
    if ($total -gt 0) { $metrics.ram_percent = [math]::Round($used / $total * 100, 0) }
} catch {}
if ($gpuName) {
    $metrics.gpu_name = $gpuName
    $metrics.gpu_percent = (Avg 1)
    $metrics.gpu_mem_used_gb = [math]::Round((Avg 2) / 1024, 1)
    $metrics.gpu_mem_total_gb = [math]::Round($gpuTotal / 1024, 1)
}
Write-JsonAtomic $metrics (Join-Path $stateDir 'metrics.json')
