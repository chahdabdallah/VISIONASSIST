$ErrorActionPreference = "Stop"

# Project root
$root = Split-Path -Parent $PSScriptRoot

# Find the active Wi-Fi connection
$wifi = Get-NetIPConfiguration |
    Where-Object {
        $_.InterfaceAlias -match "Wi-Fi|Wireless|WLAN" -and
        $_.IPv4Address -and
        $_.IPv4DefaultGateway
    } |
    Select-Object -First 1

if (-not $wifi) {
    throw "No active Wi-Fi connection with an IPv4 gateway was found."
}

$ip = $wifi.IPv4Address[0].IPAddress

Write-Host "Detected PC Wi-Fi IP: $ip" -ForegroundColor Green

# Generate a configuration for the current network
$configDir = Join-Path $root ".local"
New-Item -ItemType Directory -Path $configDir -Force | Out-Null

$configPath = Join-Path $configDir "livekit-lan.generated.yaml"

@"
port: 7880

rtc:
  udp_port: 7882
  tcp_port: 7881
  use_external_ip: false
  advertise_internal_ip: true
  require_ipv4: true
  ips:
    includes:
      - $ip/32
"@ | Set-Content -Path $configPath -Encoding ASCII

$livekit = "$env:USERPROFILE\develop\livekit\livekit-server.exe"

if (-not (Test-Path $livekit)) {
    throw "LiveKit executable not found: $livekit"
}

Write-Host "Starting LiveKit on $ip" -ForegroundColor Cyan
Write-Host "Signaling: ws://${ip}:7880"
Write-Host "Media: UDP 7882 / TCP 7881"
Write-Host "Configuration: $configPath"

& $livekit `
    --dev `
    --config $configPath `
    --bind 0.0.0.0 `
    --node-ip $ip
