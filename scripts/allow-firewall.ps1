$ErrorActionPreference = 'Continue'
Write-Host 'VISIONASSIST firewall setup (local network only)' -ForegroundColor Cyan
$blocks = @(Get-NetFirewallRule -Direction Inbound -Action Block -Enabled True | Where-Object DisplayName -match 'python|docker')
if ($blocks.Count -gt 0) {
    $blocks | Format-Table DisplayName, Profile
    $blocks | Disable-NetFirewallRule
    Write-Host "Disabled $($blocks.Count) block rule(s) for Python/Docker." -ForegroundColor Yellow
} else { Write-Host 'No Python/Docker block rules found.' }
Get-NetFirewallRule -DisplayName 'VISIONASSIST TCP','VISIONASSIST UDP' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName 'VISIONASSIST TCP' -Direction Inbound -Protocol TCP -LocalPort 8000,7880,7881 -Action Allow -Profile Private -RemoteAddress LocalSubnet | Out-Null
New-NetFirewallRule -DisplayName 'VISIONASSIST UDP' -Direction Inbound -Protocol UDP -LocalPort 7882 -Action Allow -Profile Private -RemoteAddress LocalSubnet | Out-Null
Write-Host 'Allowed ports 8000, 7880, 7881 (TCP) and 7882 (UDP) on Private networks, local devices only.' -ForegroundColor Green
Get-NetConnectionProfile | Format-Table InterfaceAlias, Name, NetworkCategory
Read-Host 'Done. Press Enter to close'
