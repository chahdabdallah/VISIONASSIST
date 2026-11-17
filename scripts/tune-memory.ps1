# One-time memory tuning for the VISIONASSIST demo on a 16 GB CPU-only laptop.
# - Ollama: one request slot, one loaded model (user environment variables).
# - Docker/WSL2: cap the Linux VM at 2 GB RAM / 2 CPUs (~/.wslconfig).
# - Restarts Ollama and Docker Desktop so both pick the settings up.
# Writes a log to .local\logs\tune-memory.log and reports free RAM.
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root '.local\logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir 'tune-memory.log'
function Log([string]$m) { $line = "$(Get-Date -Format 'HH:mm:ss') $m"; Write-Host $line; Add-Content -Path $log -Value $line }
function FreeGB { [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2) }
Set-Content -Path $log -Value "tune-memory started $(Get-Date)"
Log "Available RAM before: $(FreeGB) GB"

# 1. Ollama environment (user scope, persistent).
$vars = @{ OLLAMA_NUM_PARALLEL = '1'; OLLAMA_MAX_LOADED_MODELS = '1'; OLLAMA_KEEP_ALIVE = '1h' }
foreach ($k in $vars.Keys) {
    [Environment]::SetEnvironmentVariable($k, $vars[$k], 'User')
    Set-Item -Path "Env:$k" -Value $vars[$k]
    Log "Set user env $k=$($vars[$k])"
}

# 2. WSL2 memory cap for Docker Desktop.
$wslConfig = Join-Path $env:USERPROFILE '.wslconfig'
$desired = "[wsl2]`r`nmemory=2GB`r`nprocessors=2`r`n"
if (Test-Path -LiteralPath $wslConfig) {
    $current = Get-Content -LiteralPath $wslConfig -Raw
    if ($current -notmatch '(?m)^\s*memory\s*=') {
        Copy-Item -LiteralPath $wslConfig -Destination "$wslConfig.bak" -Force
        if ($current -match '(?m)^\s*\[wsl2\]') {
            $current = $current -replace '(?m)^\s*\[wsl2\]\s*', "[wsl2]`r`nmemory=2GB`r`nprocessors=2`r`n"
        } else {
            $current = $desired + $current
        }
        Set-Content -LiteralPath $wslConfig -Value $current -NoNewline
        Log "Added memory cap to existing $wslConfig (backup: .wslconfig.bak)"
    } else {
        Log "$wslConfig already has a memory setting; left unchanged"
    }
} else {
    Set-Content -LiteralPath $wslConfig -Value $desired -NoNewline
    Log "Created $wslConfig (memory=2GB, processors=2)"
}

# 3. Restart Ollama so it reads the new variables.
Get-Process -Name 'ollama app', 'ollama' -ErrorAction SilentlyContinue | ForEach-Object {
    Log "Stopping $($_.ProcessName) (pid $($_.Id))"; Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 2
$ollamaApp = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'
$ollamaExe = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
if (Test-Path -LiteralPath $ollamaApp) { Start-Process -FilePath $ollamaApp; Log 'Started Ollama tray app' }
elseif (Test-Path -LiteralPath $ollamaExe) { Start-Process -FilePath $ollamaExe -ArgumentList 'serve' -WindowStyle Hidden; Log 'Started ollama serve' }
else { Log 'WARNING: Ollama executable not found; start Ollama manually' }

# 4. Restart WSL/Docker so the memory cap applies.
$dockerExe = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
Get-Process -Name 'Docker Desktop', 'com.docker.backend', 'com.docker.build' -ErrorAction SilentlyContinue | ForEach-Object {
    Log "Stopping $($_.ProcessName) (pid $($_.Id))"; Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 3
& wsl.exe --shutdown
Log "wsl --shutdown exit code $LASTEXITCODE"
Start-Sleep -Seconds 3
if (Test-Path -LiteralPath $dockerExe) {
    Start-Process -FilePath $dockerExe
    Log 'Started Docker Desktop; waiting for the engine...'
    $until = (Get-Date).AddMinutes(3)
    do {
        Start-Sleep -Seconds 5
        & docker info *> $null
        $ok = ($LASTEXITCODE -eq 0)
    } while (-not $ok -and (Get-Date) -lt $until)
    if ($ok) { Log 'Docker engine is ready' } else { Log 'WARNING: Docker engine not ready after 3 minutes' }
} else { Log "WARNING: Docker Desktop not found at $dockerExe" }

# 5. Ollama readiness.
$until = (Get-Date).AddSeconds(60); $ready = $false
do {
    try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 3 | Out-Null; $ready = $true } catch { Start-Sleep -Seconds 2 }
} while (-not $ready -and (Get-Date) -lt $until)
Log "Ollama reachable: $ready"

Start-Sleep -Seconds 10
Log "Available RAM after: $(FreeGB) GB"
Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 12 |
    ForEach-Object { Log ("  {0,-34} {1,8:N0} MB" -f $_.ProcessName, ($_.WorkingSet64 / 1MB)) }
Log 'tune-memory finished'
