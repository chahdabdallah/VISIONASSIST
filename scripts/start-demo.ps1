# Start the VISIONASSIST local demo stack from one PowerShell command.
# Reuses a healthy PostgreSQL service, recreates the project LiveKit container
# for the current LAN address, and restarts only verified VISIONASSIST API/UI
# listeners. It never prints credentials or creates a new user/session.
[CmdletBinding()]
param(
    [string]$ProjectRoot = '',
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = Split-Path -Parent $PSScriptRoot
}
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$dashboardRoot = Join-Path $ProjectRoot 'dashboard'
$python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$backendLauncher = Join-Path $ProjectRoot 'scripts\run-backend-lan.ps1'
$composeFile = Join-Path $ProjectRoot 'infra\livekit\compose.yaml'
$livekitEnv = Join-Path $ProjectRoot 'infra\livekit\.env'
$rootEnv = Join-Path $ProjectRoot '.env'

foreach ($required in @($dashboardRoot, $python, $backendLauncher, $composeFile, $livekitEnv, $rootEnv)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Required VISIONASSIST item is missing: $required" }
}
if (-not (Test-Path -LiteralPath (Join-Path $dashboardRoot 'node_modules'))) {
    throw 'Dashboard packages are not installed. Install them once with npm ci from dashboard/.'
}

# Fail early when the local AI artifacts have not been installed or were
# truncated. This prevents a "healthy" demo startup with a silent voice path.
$whisperEntry = Get-Content -LiteralPath $rootEnv | Where-Object { $_ -match '^STT_MODEL_DIRECTORY=' } | Select-Object -First 1
$whisperPath = if ($whisperEntry) { ($whisperEntry -replace '^STT_MODEL_DIRECTORY=', '').Trim().Trim('"').Trim("'") } else { '' }
if ([string]::IsNullOrWhiteSpace($whisperPath)) { throw 'STT_MODEL_DIRECTORY is missing from .env.' }
$whisperModel = Join-Path $whisperPath 'model.bin'
if (-not (Test-Path -LiteralPath $whisperModel)) {
    throw "Whisper model is missing. Install the pinned local AI models before starting the demo: $whisperModel"
}
if ((Get-Item -LiteralPath $whisperModel).Length -ne 483546902 -or
    (Get-FileHash -LiteralPath $whisperModel -Algorithm SHA256).Hash.ToLowerInvariant() -ne '3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671') {
    throw 'Whisper model size or checksum does not match the pinned model manifest.'
}
foreach ($artifact in @('config.json', 'tokenizer.json', 'vocabulary.txt')) {
    if (-not (Test-Path -LiteralPath (Join-Path $whisperPath $artifact))) {
        throw "Whisper model folder is incomplete; missing $artifact."
    }
}
$piperRoot = Join-Path (Join-Path $env:USERPROFILE 'Desktop\VISIONASSIST-ai-models') 'piper'
$piperArtifacts = @(
    @{ Name = 'en_US-ljspeech-medium.onnx'; Bytes = 63531379; Hash = '6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22' },
    @{ Name = 'fr_FR-mls-medium.onnx'; Bytes = 76733750; Hash = '0ed223f78466917f2bae05ee90096ce69ab1fdeb251f55590d0e7422d234e162' }
)
foreach ($artifact in $piperArtifacts) {
    $path = Join-Path $piperRoot $artifact.Name
    if (-not (Test-Path -LiteralPath $path)) { throw "Pinned Piper voice is missing: $($artifact.Name)" }
    if ((Get-Item -LiteralPath $path).Length -ne $artifact.Bytes -or
        (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $artifact.Hash) {
        throw "Pinned Piper voice size or checksum is invalid: $($artifact.Name)"
    }
    if (-not (Test-Path -LiteralPath "$path.json")) { throw "Piper voice metadata is missing: $($artifact.Name).json" }
}
Write-Host 'Pinned Whisper and English/French Piper models passed size and checksum checks.' -ForegroundColor Green

function Get-ListenerPids([int]$Port) {
    @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique)
}

function Stop-VerifiedListener([int]$Port, [string]$Service) {
    foreach ($processId in (Get-ListenerPids $Port)) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction SilentlyContinue
        if (-not $proc) { throw "Port $Port is occupied by a process that could not be identified; stopping safely." }
        $command = [string]$proc.CommandLine
        $executable = [string]$proc.ExecutablePath
        $owned = $false
        $ownedPids = @([int]$processId)
        if ($Service -eq 'backend') {
            $backendArgs = $command -match 'uvicorn\s+backend\.app\.main:app'
            if ($executable -ieq $python -and $backendArgs) {
                $owned = $true
            } elseif ($backendArgs) {
                # Windows' venv launcher may spawn the base Python executable.
                # Accept it only when its direct parent is this repo's venv
                # Python running the same exact Uvicorn application.
                $parent = Get-CimInstance Win32_Process -Filter "ProcessId = $($proc.ParentProcessId)" -ErrorAction SilentlyContinue
                if ($parent -and ([string]$parent.CommandLine).Contains($python) -and
                    ([string]$parent.CommandLine -match 'uvicorn\s+backend\.app\.main:app')) {
                    $owned = $true
                    $ownedPids += [int]$parent.ProcessId
                }
            }
        } elseif ($Service -eq 'dashboard') {
            $owned = ($proc.Name -ieq 'node.exe') -and ($command -match 'vite') -and
                ($command.IndexOf($dashboardRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0)
        }
        if (-not $owned) {
            throw "Port $Port is already used by a process that is not verifiably this VISIONASSIST $Service. It was left running."
        }
        Stop-Process -Id $ownedPids -Force
        Write-Host "Restarting VISIONASSIST $Service (port $Port)…" -ForegroundColor Yellow
    }
}

function Stop-ProjectWorkerTree([string]$ModulePattern, [string]$Label) {
    # Uvicorn/venv and multiprocessing use small launcher processes on
    # Windows. Stop the verified project root and every child so an old AI
    # model cannot survive a demo restart and consume several GB of RAM.
    $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
    $matches = @($all | Where-Object {
        $candidate = $_
        $parent = $all | Where-Object {
            $_.ProcessId -eq $candidate.ParentProcessId
        } | Select-Object -First 1
        ([string]$candidate.CommandLine) -match $ModulePattern -and (
            ([string]$candidate.ExecutablePath -ieq $python) -or
            ([string]$candidate.CommandLine).IndexOf($ProjectRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0 -or
            ($parent -and ([string]$parent.CommandLine).IndexOf($python, [StringComparison]::OrdinalIgnoreCase) -ge 0)
        )
    })
    if ($matches.Count -eq 0) { return }

    $toStop = [Collections.Generic.HashSet[int]]::new()
    foreach ($match in $matches) { [void]$toStop.Add([int]$match.ProcessId) }
    $changed = $true
    while ($changed) {
        $changed = $false
        foreach ($process in $all) {
            if ($toStop.Contains([int]$process.ParentProcessId) -and
                $toStop.Add([int]$process.ProcessId)) {
                $changed = $true
            }
        }
    }
    foreach ($processId in @($toStop) | Sort-Object -Descending) {
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
    }
    Write-Host "Stopped old VISIONASSIST $Label processes." -ForegroundColor Yellow
}

function Wait-Http([string]$Url, [int]$Seconds = 40) {
    $until = (Get-Date).AddSeconds($Seconds)
    do {
        try {
            $response = Invoke-WebRequest -Uri $Url -TimeoutSec 2 -UseBasicParsing
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) { return $true }
        } catch {}
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $until)
    return $false
}

# Determine one active Wi-Fi/LAN interface. Do not guess from VMware/WSL IPs.
# This laptop's own Windows mobile hotspot (always 192.168.137.x): the phone
# joins the laptop, so use that address first. A phone acting as the hotspot
# cannot carry the live video (Android WebRTC ignores its own hotspot network).
# Private VPN (Tailscale or ZeroTier): the phone reaches the laptop from any
# network, including 4G. Used first when connected; set VISIONASSIST_NETWORK=lan
# before starting to use the Wi-Fi/hotspot address instead.
$vpn = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
    $_.IPAddress -notmatch '^169\.254\.' -and
    (($_.InterfaceAlias -match '(?i)^Tailscale' -and $_.IPAddress -like '100.*') -or $_.InterfaceAlias -match '(?i)ZeroTier')
} | Sort-Object { if ($_.InterfaceAlias -match '(?i)^Tailscale') { 0 } else { 1 } })
$hotspot = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
    $_.IPAddress -like '192.168.137.*' -and $_.InterfaceAlias -match '(?i)Local Area Connection\*'
})
if ($vpn.Count -ge 1 -and $env:VISIONASSIST_NETWORK -ne 'lan') {
    $ip = $vpn[0].IPAddress
    Write-Host "Using private VPN $($vpn[0].InterfaceAlias) at $ip (phone must be connected to the same VPN)" -ForegroundColor Cyan
} elseif ($hotspot.Count -eq 1) {
    $ip = $hotspot[0].IPAddress
    Write-Host "Using this laptop's mobile hotspot at $ip" -ForegroundColor Cyan
} else {
    $networks = @(Get-NetIPConfiguration | Where-Object {
        $_.IPv4Address -and $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' -and
        $_.InterfaceAlias -notmatch '(?i)VMware|Hyper-V|WSL|Loopback'
    })
    if ($networks.Count -eq 0) {
        # A phone hotspot with mobile data off may hand out no default gateway.
        # Fall back to the single connected Wi-Fi/LAN adapter with a real IPv4.
        $networks = @(Get-NetIPConfiguration | Where-Object {
            $_.IPv4Address -and $_.NetAdapter.Status -eq 'Up' -and
            $_.IPv4Address[0].IPAddress -notmatch '^169\.254\.' -and $_.NetAdapter.InterfaceDescription -notmatch '(?i)VirtualBox|VMware|Hyper-V|ZeroTier|Tailscale' -and
            $_.InterfaceAlias -notmatch '(?i)VMware|Hyper-V|WSL|Loopback|vEthernet|Bluetooth|Local Area Connection\*'
        })
    }
    if ($networks.Count -ne 1) {
        Get-NetIPConfiguration | Where-Object { $_.IPv4Address } | Format-Table InterfaceAlias, IPv4Address, IPv4DefaultGateway
        throw 'Connect the PC to one Wi-Fi or hotspot network, then run this launcher again.'
    }
    $ip = $networks[0].IPv4Address[0].IPAddress
    Write-Host "Using network $($networks[0].InterfaceAlias) at $ip" -ForegroundColor Cyan
}

# Ensure the dedicated local PostgreSQL 16 service and its configured port work.
$pgService = Get-Service -Name 'postgresql-x64-16' -ErrorAction SilentlyContinue
if ($pgService -and $pgService.Status -ne 'Running') {
    try { Start-Service -Name $pgService.Name } catch { throw 'PostgreSQL 16 is stopped. Start its Windows service (administrator access may be required), then retry.' }
}
$dbUrlLine = Get-Content -LiteralPath $rootEnv | Where-Object { $_ -match '^TEST_DATABASE_URL=' } | Select-Object -First 1
if (-not $dbUrlLine) { throw 'TEST_DATABASE_URL is missing from the project .env file.' }
$dbUrlText = ($dbUrlLine -replace '^TEST_DATABASE_URL=', '').Trim().Trim('"').Trim("'")
try {
    $dbUrl = [Uri]($dbUrlText -replace '^postgresql\+psycopg://', 'postgresql://')
    $dbPort = if ($dbUrl.Port -gt 0) { $dbUrl.Port } else { 5432 }
} catch { throw 'TEST_DATABASE_URL is malformed; its value was not displayed.' }
$dbProbe = Test-NetConnection -ComputerName 127.0.0.1 -Port $dbPort -WarningAction SilentlyContinue
if (-not $dbProbe.TcpTestSucceeded) { throw "PostgreSQL is not reachable on local port $dbPort. Database was not restarted." }
Write-Host "PostgreSQL is reachable on port $dbPort (healthy database reused)." -ForegroundColor Green

# Refresh LiveKit's advertised address so QR pairing follows today's network.
$livekitLines = Get-Content -LiteralPath $livekitEnv
foreach ($name in @('LIVEKIT_API_KEY', 'LIVEKIT_API_SECRET')) {
    $entry = $livekitLines | Where-Object { $_ -match "^$name=" } | Select-Object -First 1
    if (-not $entry) { throw "Missing $name in infra/livekit/.env; value was not displayed." }
    Set-Item -Path "Env:$name" -Value ($entry.Substring($name.Length + 1).Trim().Trim('"').Trim("'"))
}
$env:LIVEKIT_NODE_IP = $ip
Write-Host 'Refreshing the VISIONASSIST LiveKit container…' -ForegroundColor Cyan
& docker compose --env-file $livekitEnv -f $composeFile up -d --force-recreate livekit
if ($LASTEXITCODE -ne 0) { throw 'LiveKit failed to start. Check Docker Desktop and the LiveKit container logs.' }

# Start Ollama before FastAPI so its AI readiness check sees the VLM on the
# first dashboard request. Reuse a healthy Ollama process and model.
$ollamaReady = $false
$ollamaExe = (Get-Command 'ollama.exe' -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $ollamaExe) {
    foreach ($candidate in @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'),
        (Join-Path $env:ProgramFiles 'Ollama\ollama.exe')
    )) {
        if (Test-Path -LiteralPath $candidate) { $ollamaExe = $candidate; break }
    }
}
if (-not (Get-NetTCPConnection -State Listen -LocalPort 11434 -ErrorAction SilentlyContinue)) {
    if (-not $ollamaExe) { throw 'Ollama is not installed; install it before starting the local AI demo.' }
    Start-Process -FilePath $ollamaExe -ArgumentList 'serve' -WindowStyle Hidden | Out-Null
    $ollamaUntil = (Get-Date).AddSeconds(45)
    while ((Get-Date) -lt $ollamaUntil -and
        -not (Get-NetTCPConnection -State Listen -LocalPort 11434 -ErrorAction SilentlyContinue)) {
        Start-Sleep -Milliseconds 500
    }
}
$ollamaCheckUntil = (Get-Date).AddSeconds(30)
do {
    try {
        $tags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 5
        $ollamaReady = [bool]($tags.models | Where-Object { $_.name -eq 'qwen2.5vl:3b' })
    } catch {
        $ollamaReady = $false
    }
    if (-not $ollamaReady) { Start-Sleep -Milliseconds 500 }
} while (-not $ollamaReady -and (Get-Date) -lt $ollamaCheckUntil)
if (-not $ollamaReady) { throw 'Ollama is unavailable or qwen2.5vl:3b is missing. Start Ollama and install that model first.' }
Write-Host 'Ollama and qwen2.5vl:3b are ready.' -ForegroundColor Green

# Start from a known memory state. The model is loaded again only when a
# question actually reaches visual answer generation.
try {
    Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:11434/api/generate' `
        -ContentType 'application/json' -Body '{"model":"qwen2.5vl:3b","keep_alive":0}' `
        -TimeoutSec 15 | Out-Null
    Write-Host 'Released any idle visual-answer model from RAM.' -ForegroundColor Green
} catch {
    Write-Warning 'The idle Ollama model could not be released; startup will continue.'
}

# Only stop listeners we can prove belong to this repository.
Stop-VerifiedListener 8000 'backend'
Stop-VerifiedListener 5173 'dashboard'
Stop-ProjectWorkerTree 'backend\.app\.speech\.worker' 'speech worker'
Stop-ProjectWorkerTree 'backend\.app\.services\.vision_worker_adapter' 'vision worker'

# This existing launcher sets the private DB/LiveKit config, runs the API and
# starts the speech queue consumer only when its configured Whisper model exists.
$backendCommand = "& '$($backendLauncher.Replace("'", "''"))' -ProjectRoot '$($ProjectRoot.Replace("'", "''"))' -SkipLiveKitRestart"
$backendEncoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($backendCommand))
Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-NoExit', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $backendEncoded) | Out-Null
Write-Host 'Starting FastAPI and configured speech worker…' -ForegroundColor Cyan
if (-not (Wait-Http 'http://127.0.0.1:8000/health' 120)) { throw 'FastAPI did not become healthy within 120 seconds. Keep its window open and inspect its startup error.' }
Write-Host 'FastAPI health check passed.' -ForegroundColor Green

$speechWorkerUntil = (Get-Date).AddSeconds(20)
$speechWorkerRunning = $false
do {
    $speechWorkers = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.CommandLine -match 'backend\.app\.speech\.worker' -and
        $_.CommandLine.IndexOf($ProjectRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
        $_.CommandLine.Contains($whisperPath)
    })
    if ($speechWorkers.Count -gt 0) { $speechWorkerRunning = $true; break }
    Start-Sleep -Milliseconds 500
} while ((Get-Date) -lt $speechWorkerUntil)
if (-not $speechWorkerRunning) { throw 'The configured speech worker process did not stay running. Inspect .local\speech-worker.stderr.log.' }
Write-Host 'Whisper speech worker is running with the verified model.' -ForegroundColor Green

$dashboardCommand = "Set-Location -LiteralPath '$($dashboardRoot.Replace("'", "''"))'; npm.cmd run dev -- --host 127.0.0.1"
$dashboardEncoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($dashboardCommand))
Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-NoExit', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $dashboardEncoded) | Out-Null
if (-not (Wait-Http 'http://127.0.0.1:5173/live')) { throw 'Dashboard did not become reachable. Inspect its Vite window.' }

# The phone and PC pairing QR contains only the current network addresses.
Write-Host "Dashboard: http://127.0.0.1:5173/live" -ForegroundColor Green
Write-Host "Phone backend address: http://${ip}:8000"
Write-Host "Phone LiveKit address: ws://${ip}:7880"

if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:5173/live' | Out-Null }
Write-Host 'Demo services are running. Open the phone app and scan the dashboard pairing QR in Settings > Connection.' -ForegroundColor Cyan
Write-Host 'The per-session vision worker starts when the phone creates a session; it is not a separate global service.' -ForegroundColor DarkCyan
