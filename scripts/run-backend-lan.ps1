# Starts FastAPI with the current laptop LAN address exposed for phone pairing.
# Run this after changing Wi-Fi/hotspot. It does not print passwords or tokens.
[CmdletBinding()]
param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [switch]$SkipLiveKitRestart,
    [switch]$SkipSpeechWorker
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path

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
    $network = @(Get-NetIPConfiguration | Where-Object {
        $_.IPv4Address -and $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' -and
        $_.InterfaceAlias -notmatch 'VMware|Hyper-V|WSL|Loopback'
    })
    if ($network.Count -eq 0) {
        # A phone hotspot with mobile data off may hand out no default gateway.
        $network = @(Get-NetIPConfiguration | Where-Object {
            $_.IPv4Address -and $_.NetAdapter.Status -eq 'Up' -and
            $_.IPv4Address[0].IPAddress -notmatch '^169\.254\.' -and $_.NetAdapter.InterfaceDescription -notmatch '(?i)VirtualBox|VMware|Hyper-V|ZeroTier|Tailscale' -and
            $_.InterfaceAlias -notmatch '(?i)VMware|Hyper-V|WSL|Loopback|vEthernet|Bluetooth|Local Area Connection\*'
        })
    }
    if ($network.Count -ne 1) {
        Get-NetIPConfiguration | Where-Object { $_.IPv4Address } | Format-Table InterfaceAlias, IPv4Address, IPv4DefaultGateway
        throw 'Connect one trusted Wi-Fi or hotspot network, then run this command again.'
    }
    
    $ip = $network[0].IPv4Address[0].IPAddress
}
$backendUrl = "http://${ip}:8000"
$livekitUrl = "ws://${ip}:7880"

function Read-EnvValue([string]$Path, [string]$Name) {
    $line = Get-Content -LiteralPath $Path | Where-Object { $_ -match "^$([regex]::Escape($Name))=" } | Select-Object -First 1
    if ($null -eq $line) { return $null }
    $value = $line.Substring($Name.Length + 1).Trim()
    if ($value.Length -ge 2 -and (($value.StartsWith("'") -and $value.EndsWith("'")) -or ($value.StartsWith('"') -and $value.EndsWith('"')))) {
        $value = $value.Substring(1, $value.Length - 2)
    }
    return $value
}

$rootEnv = Join-Path $ProjectRoot '.env'
$livekitEnv = Join-Path $ProjectRoot 'infra\livekit\.env'
$python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $rootEnv) -or !(Test-Path -LiteralPath $livekitEnv) -or !(Test-Path -LiteralPath $python)) {
    throw 'Expected .env, infra\livekit\.env, and .venv\Scripts\python.exe under the project root.'
}
if (Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue) {
    throw 'Port 8000 is already in use. Stop the old FastAPI window first, then run this command again.'
}

$env:DATABASE_URL = Read-EnvValue $rootEnv 'TEST_DATABASE_URL'
$env:LIVEKIT_API_KEY = Read-EnvValue $livekitEnv 'LIVEKIT_API_KEY'
$env:LIVEKIT_API_SECRET = Read-EnvValue $livekitEnv 'LIVEKIT_API_SECRET'
if ([string]::IsNullOrWhiteSpace($env:DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:LIVEKIT_API_KEY) -or [string]::IsNullOrWhiteSpace($env:LIVEKIT_API_SECRET)) {
    throw 'The required local database or LiveKit configuration is missing.'
}

$secretPath = Join-Path $ProjectRoot '.local\dev-secrets.clixml'
if (Test-Path -LiteralPath $secretPath) {
    $secrets = Import-Clixml -LiteralPath $secretPath
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secrets.AuthSecret)
    try { $env:AUTH_JWT_SECRET = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}

$env:LIVEKIT_URL = $livekitUrl
$env:PUBLIC_BACKEND_URL = $backendUrl
$env:PUBLIC_LIVEKIT_URL = $livekitUrl
$env:WORKER_COMMAND = @($python, '-m', 'backend.app.services.vision_worker_adapter') |
    ConvertTo-Json -Compress
# The local demonstration runtime processes English/French printed text as well
# as objects. PaddleOCR is loaded lazily by the worker, so it does not slow API
# startup; it is initialized only after the first selected camera frame.
$env:VISION_OCR_ENABLED = 'true'
$env:VISION_IMAGE_ENHANCEMENT_ENABLED = 'true'
$env:VISION_FACE_PERSON_GATE_ENABLED = 'false'
# The presentation laptop has 16 GB RAM. Running YOLO-World/CLIP, Whisper,
# PaddleOCR and Qwen-VL together can exhaust memory and make a valid answer
# fail. YOLOX covers common objects quickly; Qwen-VL remains the visual
# fallback for doors and broader scene descriptions. The hybrid backend stays
# available for higher-memory deployments through VISION_DETECTION_BACKEND.
# YOLO11s + YOLOE consensus (weights in %LOCALAPPDATA%\VISIONASSIST);
# falls back to YOLOX automatically if they are missing.
$env:VISION_DETECTION_BACKEND = 'accurate'
$env:LIVEKIT_TOKEN_TTL_SECONDS = '900'
$env:QUESTION_PROCESSING_DEADLINE_SECONDS = '86400'
$env:VISION_IMAGE_ENHANCEMENT_ENABLED = 'true'
# Loading the real local OCR/detection pipeline can exceed the conservative
# control default, while the backend validation still caps this at 30 seconds.
$env:WORKER_CONTROL_TIMEOUT_SECONDS = '30'

# The speech queue is a private local service: it consumes only authenticated
# WAV uploads from this database and never exposes the model or raw audio over
# the public API. Start one worker alongside the API when a checked local model
# is configured. Its advisory lock makes a duplicate launcher harmless.
$speechModelDirectory = Read-EnvValue $rootEnv 'STT_MODEL_DIRECTORY'
if (!$SkipSpeechWorker -and -not [string]::IsNullOrWhiteSpace($speechModelDirectory)) {
    if (Test-Path -LiteralPath (Join-Path $speechModelDirectory 'model.bin')) {
        $existingSpeechWorker = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
            $_.CommandLine -match 'backend\.app\.speech\.worker' -and
            $_.CommandLine.IndexOf($speechModelDirectory, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
            (($_.ExecutablePath -ieq $python) -or
                $_.CommandLine.IndexOf($python, [StringComparison]::OrdinalIgnoreCase) -ge 0)
        })
        if ($existingSpeechWorker.Count -gt 0) {
            Write-Host 'Speech worker is already running with this project and model; reusing it.' -ForegroundColor Green
        } else {
            $speechLogDirectory = Join-Path $ProjectRoot '.local'
            New-Item -ItemType Directory -Force -Path $speechLogDirectory | Out-Null
            $speechOutLog = Join-Path $speechLogDirectory 'speech-worker.stdout.log'
            $speechErrLog = Join-Path $speechLogDirectory 'speech-worker.stderr.log'
            Start-Process -FilePath $python `
                -ArgumentList @('-u', '-m', 'backend.app.speech.worker', '--model-dir', $speechModelDirectory) `
                -WorkingDirectory $ProjectRoot `
                -WindowStyle Hidden `
                -RedirectStandardOutput $speechOutLog `
                -RedirectStandardError $speechErrLog
            Write-Host "Speech worker starting (logs: $speechOutLog)" -ForegroundColor Cyan
        }
    } else {
        Write-Warning 'STT_MODEL_DIRECTORY does not contain model.bin; speech transcription is not started.'
    }
} elseif (!$SkipSpeechWorker) {
    Write-Warning 'STT_MODEL_DIRECTORY is not configured; speech transcription is not started.'
}

if (!$SkipLiveKitRestart) {
    $composePath = Join-Path $ProjectRoot 'infra\livekit\compose.yaml'
    if (!(Get-Command docker -ErrorAction SilentlyContinue) -or !(Test-Path -LiteralPath $composePath)) {
        throw 'Docker Desktop or infra\livekit\compose.yaml is unavailable. Start LiveKit before starting FastAPI.'
    }
    # Docker Compose uses this process-scoped value instead of the stale .env IP.
    $env:LIVEKIT_NODE_IP = $ip
    Write-Host 'Refreshing LiveKit for the current network address…' -ForegroundColor Cyan
    & docker compose -f $composePath up -d --force-recreate
    if ($LASTEXITCODE -ne 0) { throw 'LiveKit could not be refreshed. Check Docker Desktop, then retry.' }
}

Write-Host "Phone pairing address: $backendUrl" -ForegroundColor Cyan
Write-Host "LiveKit address: $livekitUrl" -ForegroundColor Cyan
Write-Host 'FastAPI is starting on all network interfaces. Keep this window open.' -ForegroundColor Green
Set-Location -LiteralPath $ProjectRoot
& $python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
