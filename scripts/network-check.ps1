$out = Join-Path (Split-Path -Parent $PSScriptRoot) '.local\diag\network-check.txt'
& {
  "== $(Get-Date)"
  "== Networks"
  Get-NetIPConfiguration | Where-Object { $_.IPv4Address } | Format-Table InterfaceAlias, @{n='IPv4';e={$_.IPv4Address[0].IPAddress}}, @{n='Gateway';e={$_.IPv4DefaultGateway.NextHop}} -AutoSize | Out-String
  Get-NetConnectionProfile | Format-Table InterfaceAlias, Name, NetworkCategory -AutoSize | Out-String
  "== Listening ports"
  Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object LocalPort -in 8000,7880,7881,5173 | Format-Table LocalAddress, LocalPort, OwningProcess -AutoSize | Out-String
  Get-NetUDPEndpoint -ErrorAction SilentlyContinue | Where-Object LocalPort -eq 7882 | Format-Table LocalAddress, LocalPort, OwningProcess -AutoSize | Out-String
  "== Firewall rules"
  Get-NetFirewallRule -DisplayName 'VISIONASSIST*' -ErrorAction SilentlyContinue | Format-Table DisplayName, Enabled, Profile, Action -AutoSize | Out-String
  "== LiveKit container"
  docker ps --filter name=visionassist-livekit --format '{{.Names}} {{.Status}} {{.Ports}}' 2>&1
  docker inspect visionassist-livekit --format '{{json .Config.Cmd}}' 2>&1
  "== Latest sessions (created | status | stop requested | updated)"
  & (Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'session_check.py') 2>&1
  "== LiveKit log (last 120 lines)"
  docker logs --tail 120 visionassist-livekit 2>&1
} *> $out
Write-Host "Saved to $out" -ForegroundColor Green
Start-Sleep -Seconds 3
