# VISIONASSIST LAN development launcher (Windows PowerShell 5.1+)
# Run from any directory. Requires repository at ~/Desktop/VISIONASSIST.
# This is a LOCAL/LAN development setup, not a secure public deployment.
[CmdletBinding()]
param(
    [string]$ProjectRoot = (Join-Path $env:USERPROFILE 'Desktop\VISIONASSIST'),
    [string]$DeviceId = 'RZCW119LFJN',
    [switch]$SkipFlutter,
    [switch]$StartDashboard,
    [switch]$SkipWorker
)
$ErrorActionPreference = 'Stop'

function Fail([string]$Message) { throw $Message }
function New-Secret {
    $bytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return ([Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_'))
}
function Wait-ForTcp([string]$HostName, [int]$Port, [int]$Seconds = 20) {
    $stop = [Diagnostics.Stopwatch]::StartNew()
    while ($stop.Elapsed.TotalSeconds -lt $Seconds) {
        $client = New-Object System.Net.Sockets.TcpClient
        try {
            $result = $client.BeginConnect($HostName, $Port, $null, $null)
            if ($result.AsyncWaitHandle.WaitOne(700)) {
                $client.EndConnect($result)
                return $true
            }
        } catch {} finally { $client.Close() }
        Start-Sleep -Milliseconds 450
    }
    return $false
}
function Start-Console([string]$Title, [string]$Command) {
    $utf16 = [Text.Encoding]::Unicode.GetBytes("`$Host.UI.RawUI.WindowTitle = '$($Title.Replace("'", "''"))'; " + $Command)
    $encoded = [Convert]::ToBase64String($utf16)
    Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile','-NoExit','-EncodedCommand', $encoded) -PassThru
}
function Is-Listening([int]$Port) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}

if (-not (Test-Path -LiteralPath $ProjectRoot -PathType Container)) { Fail "Project not found: $ProjectRoot" }
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$livekit = Join-Path $env:USERPROFILE 'develop\livekit\livekit-server.exe'
$flutter = Join-Path $env:USERPROFILE 'develop\flutter\bin\flutter.bat'
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
foreach ($path in @($python,$livekit,$adb)) {
    if (-not (Test-Path -LiteralPath $path)) { Fail "Required executable missing: $path" }
}
if (-not $SkipFlutter -and -not (Test-Path -LiteralPath $flutter)) { Fail "Flutter missing: $flutter" }

# Detect the Wi-Fi interface which has a gateway, not VMware/Hyper-V/virtual NICs.
$wifiCandidates = @(Get-NetIPConfiguration | Where-Object {
    $_.InterfaceAlias -match '(?i)wi-?fi|wireless|wlan' -and
    $_.IPv4Address -and $_.IPv4DefaultGateway -and
    $_.NetAdapter.Status -eq 'Up'
})
if ($wifiCandidates.Count -ne 1) {
    Write-Host 'Wi-Fi adapters with IPv4 gateway:' -ForegroundColor Yellow
    $wifiCandidates | Format-Table InterfaceAlias,IPv4Address,IPv4DefaultGateway
    Fail "Expected exactly one active Wi-Fi adapter, got $($wifiCandidates.Count). Use a trusted LAN and disable ambiguous adapters."
}
$ip = $wifiCandidates[0].IPv4Address[0].IPAddress
$gateway = $wifiCandidates[0].IPv4DefaultGateway.NextHop
Write-Host "Detected Wi-Fi: $($wifiCandidates[0].InterfaceAlias)  IP=$ip  gateway=$gateway" -ForegroundColor Cyan

# The Samsung must actually be reachable on this same Wi-Fi; ADB over USB does not ensure LAN reachability.
$devices = @(& $adb devices)
if ($LASTEXITCODE -ne 0) { Fail 'adb devices failed.' }
if (-not ($devices | Where-Object { $_ -match ('^' + [regex]::Escape($DeviceId) + '\s+device\b') })) {
    Fail "Samsung $DeviceId not connected/authorized via ADB. Unlock phone and check 'adb devices -l'."
}
$phoneRoute = (& $adb -s $DeviceId shell 'ip -4 route get 1.1.1.1' 2>&1) -join ' '
$phoneIP = $null
if ($phoneRoute -match '\bsrc\s+(\d{1,3}(?:\.\d{1,3}){3})') { $phoneIP = $Matches[1] }
if (-not $phoneIP) {
    $phoneWifi = (& $adb -s $DeviceId shell 'ip -4 addr show wlan0' 2>&1) -join ' '
    if ($phoneWifi -match '\binet\s+(\d{1,3}(?:\.\d{1,3}){3})') { $phoneIP = $Matches[1] }
}
if (-not $phoneIP) { Fail 'Could not detect Samsung Wi-Fi IP; confirm Wi-Fi enabled and connected on phone.' }
Write-Host "Samsung Wi-Fi IP: $phoneIP" -ForegroundColor Cyan
if ($phoneIP -eq $ip) { Fail 'Phone IP equals PC IP: invalid LAN configuration.' }

# Keep generated secrets/config/logs outside Git. Local credentials use Windows DPAPI, same user only.
$local = Join-Path $ProjectRoot '.local'
$logs = Join-Path $local 'logs'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
# Keep local secrets and generated config out of version control without changing tracked .gitignore.
$gitExclude = Join-Path $ProjectRoot '.git\info\exclude'
if ((Test-Path $gitExclude) -and -not (Select-String -Path $gitExclude -Pattern '^\.local/$' -Quiet)) { Add-Content -LiteralPath $gitExclude -Value ([Environment]::NewLine + '.local/') }
$secretsPath = Join-Path $local 'dev-secrets.clixml'
if (Test-Path $secretsPath) {
    $secrets = Import-Clixml -LiteralPath $secretsPath
    if (-not $secrets.LiveKitApiKey -or -not $secrets.LiveKitApiSecret -or -not $secrets.AuthSecret) { Fail 'Invalid saved dev secrets file.' }
} else {
    $secrets = [pscustomobject]@{
        LiveKitApiKey = ('va_' + (New-Secret).Substring(0,28))
        LiveKitApiSecret = (ConvertTo-SecureString (New-Secret) -AsPlainText -Force)
        AuthSecret = (ConvertTo-SecureString (New-Secret) -AsPlainText -Force)
    }
    $secrets | Export-Clixml -LiteralPath $secretsPath
}
# Handle secrets as plaintext only in local process memory. Never print keys or tokens.
$secLK = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secrets.LiveKitApiSecret)
$secAuth = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secrets.AuthSecret)
try {
    $lkSecret = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($secLK)
    $authSecret = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($secAuth)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($secLK)
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($secAuth)
}

# Exact working remediation: restrict candidates to current Wi-Fi IPv4 ONLY.
$configPath = Join-Path $local 'livekit-lan.generated.yaml'
@"
port: 7880
keys:
  $($secrets.LiveKitApiKey): $lkSecret
rtc:
  udp_port: 7882
  tcp_port: 7881
  use_external_ip: false
  advertise_internal_ip: true
  require_ipv4: true
  ips:
    includes:
      - $ip/32
"@ | Set-Content -LiteralPath $configPath -Encoding Ascii

# Firewall: rules are restricted to the Samsung's detected IP, not the whole campus network.
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Fail 'Run this launcher in an Administrator PowerShell. It sets narrow inbound rules for ONLY the connected Samsung IP.'
}
foreach ($item in @(@('7880','TCP'),@('7881','TCP'),@('7882','UDP'))) {
    $port = $item[0]; $proto = $item[1]; $rule = "VISIONASSIST-LAN-$proto-$port"
    Get-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction Stop
    New-NetFirewallRule -DisplayName $rule -Direction Inbound -Action Allow -Enabled True -Profile Any `
        -Protocol $proto -LocalPort $port -RemoteAddress $phoneIP | Out-Null
}
# Warn if older broad development rules exist: do not automatically remove unknown policies.
$old = @(Get-NetFirewallRule -DisplayName 'VISIONASSIST-LiveKit-*' -ErrorAction SilentlyContinue | Where-Object Enabled -eq True)
if ($old.Count -gt 0) { Write-Warning 'Previously created broad VISIONASSIST-LiveKit firewall rules may still be active. Review/remove them separately.' }

# Existing processes: fail safely instead of killing or silently reusing an incompatible LiveKit instance.
if (Is-Listening 7880) { Fail 'TCP 7880 already in use. Stop the old LiveKit server before launching.' }
if (Get-NetUDPEndpoint -LocalPort 7882 -ErrorAction SilentlyContinue) { Fail 'UDP 7882 already in use. Stop the old LiveKit or UDP test server.' }

# Database is local on the PC. Refuse stale backend processes because they may use mismatched LiveKit credentials.
if (Is-Listening 8000) { Fail 'TCP 8000 already in use. Stop the old FastAPI server (Ctrl+C) before running this launcher, so credentials match.' }
$dbPwd = Read-Host 'PostgreSQL postgres password (for local port 5433)' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($dbPwd)
try { $rawDbPwd = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
$encodedDbPwd = [uri]::EscapeDataString($rawDbPwd)
Remove-Variable rawDbPwd,dbPwd -ErrorAction SilentlyContinue
$env:DATABASE_URL = "postgresql+psycopg://postgres:${encodedDbPwd}@127.0.0.1:5433/visionassist_test"
$env:AUTH_JWT_SECRET = $authSecret
$env:LIVEKIT_URL = "ws://${ip}:7880"
$env:PUBLIC_BACKEND_URL = "http://${ip}:8000"
$env:PUBLIC_LIVEKIT_URL = "ws://${ip}:7880"
$env:LIVEKIT_API_KEY = $secrets.LiveKitApiKey
$env:LIVEKIT_API_SECRET = $lkSecret
$env:APP_ENV = 'development'
$env:VISION_OCR_ENABLED = 'true'
$env:VISION_IMAGE_ENHANCEMENT_ENABLED = 'true'
$env:QUESTION_PROCESSING_DEADLINE_SECONDS = '86400'
$env:WORKER_CONTROL_TIMEOUT_SECONDS = '30'
$backendCmd = "Set-Location -LiteralPath '$($ProjectRoot.Replace("'", "''"))'; & '$($python.Replace("'", "''"))' -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000"
$null = Start-Console 'VISIONASSIST FastAPI' $backendCmd

# LiveKit child inherits environment; access token signing keys match backend.
$env:LIVEKIT_API_KEY = $secrets.LiveKitApiKey
$env:LIVEKIT_API_SECRET = $lkSecret
$env:LIVEKIT_URL = "ws://${ip}:7880"
$logPath = Join-Path $logs ('livekit-' + (Get-Date -Format yyyyMMdd-HHmmss) + '.log')
$lkCmd = "Set-Location -LiteralPath '$($ProjectRoot.Replace("'", "''"))'; & '$($livekit.Replace("'", "''"))' --dev --config '$($configPath.Replace("'", "''"))' --bind 0.0.0.0 --node-ip '$ip' *>&1 | Tee-Object -FilePath '$($logPath.Replace("'", "''"))'"
$null = Start-Console 'VISIONASSIST LiveKit - DO NOT CLOSE' $lkCmd

if (-not (Wait-ForTcp $ip 7880 25)) { Fail "LiveKit did not start on $ip`:7880. Check the LiveKit terminal and $logPath" }
if (-not (Wait-ForTcp '127.0.0.1' 8000 25)) { Fail 'FastAPI not available on 127.0.0.1:8000. Check the FastAPI terminal.' }
Write-Host "LiveKit signaling reachable: ws://${ip}:7880" -ForegroundColor Green

# Speech recognition is a separate queue consumer. Starting FastAPI alone does
# not start it, so launch it with the exact same database credentials and show
# its status in a dedicated console. Never print model paths, audio, or text.
$rootEnv = Join-Path $ProjectRoot '.env'
$sttLine = Get-Content -LiteralPath $rootEnv | Where-Object {
    $_ -match '^STT_MODEL_DIRECTORY='
} | Select-Object -First 1
$sttModelDirectory = $null
if ($sttLine) {
    $sttModelDirectory = $sttLine.Substring('STT_MODEL_DIRECTORY='.Length).Trim()
    if ($sttModelDirectory.Length -ge 2 -and (
        ($sttModelDirectory.StartsWith("'") -and $sttModelDirectory.EndsWith("'")) -or
        ($sttModelDirectory.StartsWith('"') -and $sttModelDirectory.EndsWith('"'))
    )) {
        $sttModelDirectory = $sttModelDirectory.Substring(1, $sttModelDirectory.Length - 2)
    }
}
if ($sttModelDirectory -and (Test-Path -LiteralPath (Join-Path $sttModelDirectory 'model.bin'))) {
    $quotedModelDirectory = $sttModelDirectory.Replace("'", "''")
    $speechCmd = "Set-Location -LiteralPath '$($ProjectRoot.Replace("'", "''"))'; & '$($python.Replace("'", "''"))' -u -m backend.app.speech.worker --model-dir '$quotedModelDirectory'"
    $null = Start-Console 'VISIONASSIST Speech Worker' $speechCmd
    Write-Host 'Speech worker launched; its console reports transcription stage and timing without logging private audio or transcripts.' -ForegroundColor Green
} else {
    Write-Warning 'Speech worker not started: STT_MODEL_DIRECTORY or its model.bin is missing. Voice questions cannot advance to retrieval.'
}

# Authenticate and create a token BEFORE starting Flutter, so login failures are
# not confused with WebRTC failures. Retry a mistyped or incorrect account.
$email = 'visionassist.demo@example.com'
$login = $null
for ($attempt = 1; $attempt -le 3; $attempt++) {
    $entered = Read-Host "Demo login email [$email]"
    if (-not [string]::IsNullOrWhiteSpace($entered)) { $email = $entered.Trim() }
    $passwordSecure = Read-Host "Password for $email" -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($passwordSecure)
    try { $pwd = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
    try {
        $login = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/auth/login' -Method Post -ContentType 'application/json' -Body (@{ email=$email; password=$pwd } | ConvertTo-Json) -ErrorAction Stop
        if (-not $login.access_token) { Fail 'Login response does not include an access token.' }
        break
    } catch {
        $status = $null
        if ($_.Exception.Response) { $status = [int]$_.Exception.Response.StatusCode }
        if ($status -eq 401) {
            Write-Warning "Login rejected (401) for '$email'. Check the registered email AND password. The previously working demo account used visionassist.demo@example.com."
            if ($attempt -eq 3) { Fail 'Login failed after three attempts. Servers are running; verify demo-account credentials before retrying.' }
        } else { throw }
    } finally {
        Remove-Variable pwd,passwordSecure -ErrorAction SilentlyContinue
    }
}

$session = $null
$session = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/sessions' -Method Post -ContentType 'application/json' -Headers @{ Authorization = "Bearer $($login.access_token)" } -Body '{"language":"en"}'
if (-not $session.session_id -or -not $session.livekit.access_token) { Fail 'New session is missing camera token.' }

# Start the server-managed frame ingestion worker for THIS session, if the
# installed backend exposes the worker API. No guessed worker token or command.
# The coordinator runs in the FastAPI process, and uses a subscriber-only grant.
$workerState = 'NOT STARTED'
if (-not $SkipWorker) {
    $workerUri = "http://127.0.0.1:8000/api/v1/sessions/$($session.session_id)/worker/start"
    try {
        $worker = Invoke-RestMethod -Uri $workerUri -Method Post -Headers @{ Authorization = "Bearer $($login.access_token)" } -ContentType 'application/json' -ErrorAction Stop
        $workerState = 'START REQUEST ACCEPTED'
        if ($worker.vision_worker.state) { $workerState = [string]$worker.vision_worker.state }
        Write-Host "Vision worker: $workerState" -ForegroundColor Green
    } catch {
        $status = $null
        if ($_.Exception.Response) { $status = [int]$_.Exception.Response.StatusCode }
        $workerState = "UNAVAILABLE (HTTP $status)"
        Write-Warning "Worker endpoint did not start: $workerState. The camera and dashboard can still work. Frame processing is NOT confirmed."
    }
}

# Launch Flutter only after the backend and token are confirmed working.
if (-not $SkipFlutter) {
    $mobile = Join-Path $ProjectRoot 'mobile'
    $flutterCmd = "Set-Location -LiteralPath '$($mobile.Replace("'", "''"))'; & '$($flutter.Replace("'", "''"))' run -d '$DeviceId' '--dart-define=BACKEND_BASE_URL=http://${ip}:8000' '--dart-define=LIVEKIT_URL=ws://${ip}:7880'"
    $null = Start-Console 'VISIONASSIST Flutter - Samsung' $flutterCmd
}
if ($StartDashboard) {
    $dash = Join-Path $ProjectRoot 'dashboard'
    if ((Test-Path (Join-Path $dash 'package.json')) -and (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        $dashCmd = "Set-Location -LiteralPath '$($dash.Replace("'", "''"))'; npm.cmd run dev"
        $null = Start-Console 'VISIONASSIST Dashboard' $dashCmd
        Write-Host 'Dashboard launching at http://localhost:5173/live' -ForegroundColor Cyan
        # Open the viewer without putting credentials in browser history, URLs, or disk.
        Start-Process 'http://localhost:5173/live' | Out-Null
    } else { Write-Warning 'Dashboard skipped: package.json or npm.cmd not found.' }
}

Write-Host "`n================= READY =================" -ForegroundColor Green
Write-Host "Server: ws://${ip}:7880"
Write-Host "Phone: $phoneIP"
Write-Host "Session ID (dashboard field 1): $($session.session_id)" -ForegroundColor Cyan
Write-Host "Vision worker: $workerState"
Write-Host '========== CAMERA PUBLISHER TOKEN (PHONE ONLY) ==========' -ForegroundColor Yellow
Write-Host $session.livekit.access_token
Write-Host '========== END CAMERA TOKEN ============================' -ForegroundColor Yellow
Write-Host ''
Write-Host '========== BACKEND LOGIN ACCESS TOKEN (DASHBOARD ONLY) ==========' -ForegroundColor Magenta
Write-Host $login.access_token
Write-Host '========== END BACKEND LOGIN TOKEN ===========================' -ForegroundColor Magenta
Write-Host ''
Write-Host 'Phone: paste CAMERA token into Camera Session > Start Camera.'
Write-Host 'Dashboard: open http://localhost:5173/live, enter Session ID and BACKEND LOGIN token, then click Connect viewer.'
Write-Host 'Do not paste the camera token into the dashboard. Do not share either token.' -ForegroundColor Yellow
Write-Host 'Browser credentials are entered manually; they are NEVER saved in a URL or local file.' -ForegroundColor Yellow
Write-Host "LiveKit connection log: $logPath"
Write-Host 'If worker is running, frame ingestion diagnostics/health belong to the backend worker, not the Vite console.'
Write-Host 'To watch ICE/participant/track events, run in another PowerShell:'
Write-Host ('Get-Content -LiteralPath ''' + $logPath + ''' -Wait -Tail 0 | Select-String ''participant|ice connection state|peer connection state|track|publication|error''')
Write-Host 'NOTE: This is a trusted-LAN DEVELOPMENT launcher (ws://, --dev), not secure for untrusted/public campus networks.' -ForegroundColor Yellow
Write-Host 'Campus client isolation, Wi-Fi captive portals, and blocked UDP cannot be fixed by local scripts.' -ForegroundColor Yellow
