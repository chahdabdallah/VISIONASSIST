$ErrorActionPreference = 'Continue'
Write-Host 'VISIONASSIST firewall setup (local network only)' -ForegroundColor Cyan
$blocks = @(Get-NetFirewallRule -Direction Inbound -Action Block -Enabled True | Where-Object DisplayName -match 'python|docker')
if ($blocks.Count -gt 0) {
    $blocks | Format-Table DisplayName, Profile
    $blocks | Disable-NetFirewallRule
    Write-Host "Disabled $($blocks.Count) block rule(s) for Python/Docker." -ForegroundColor Yellow
} else { Write-Host 'No Python/Docker block rules found.' }
Get-NetFirewallRule -DisplayName 'VISIONASSIST TCP','VISIONASSIST UDP','VISIONASSIST Hotspot TCP','VISIONASSIST Hotspot UDP','VISIONASSIST VPN TCP','VISIONASSIST VPN UDP' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName 'VISIONASSIST TCP' -Direction Inbound -Protocol TCP -LocalPort 8000,7880,7881 -Action Allow -Profile Private -RemoteAddress LocalSubnet | Out-Null
New-NetFirewallRule -DisplayName 'VISIONASSIST UDP' -Direction Inbound -Protocol UDP -LocalPort 7882 -Action Allow -Profile Private -RemoteAddress LocalSubnet | Out-Null
# This laptop's own mobile hotspot: only phones joined to it (192.168.137.x).
New-NetFirewallRule -DisplayName 'VISIONASSIST Hotspot TCP' -Direction Inbound -Protocol TCP -LocalPort 8000,7880,7881 -Action Allow -Profile Any -RemoteAddress 192.168.137.0/24 | Out-Null
New-NetFirewallRule -DisplayName 'VISIONASSIST Hotspot UDP' -Direction Inbound -Protocol UDP -LocalPort 7882 -Action Allow -Profile Any -RemoteAddress 192.168.137.0/24 | Out-Null
# Private VPN adapters (Tailscale 100.x, ZeroTier): only devices in your own VPN.
$vpnAdapters = @(Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -match '(?i)Tailscale|ZeroTier' -or $_.Name -match '(?i)Tailscale|ZeroTier' })
foreach ($adapter in $vpnAdapters) {
    # Adapter names such as 'ZeroTier One [network id]' contain [ ], which Windows reads as a pattern.
    $alias = [System.Management.Automation.WildcardPattern]::Escape($adapter.Name)
    try {
        New-NetFirewallRule -DisplayName 'VISIONASSIST VPN TCP' -Direction Inbound -Protocol TCP -LocalPort 8000,7880,7881 -Action Allow -Profile Any -InterfaceAlias $alias -ErrorAction Stop | Out-Null
        New-NetFirewallRule -DisplayName 'VISIONASSIST VPN UDP' -Direction Inbound -Protocol UDP -LocalPort 7882 -Action Allow -Profile Any -InterfaceAlias $alias -ErrorAction Stop | Out-Null
        Write-Host "Allowed the VISIONASSIST ports on VPN adapter: $($adapter.Name)" -ForegroundColor Green
    } catch {
        # Fallback: allow only the VPN's own subnet (e.g. 10.162.135.0/24 or 100.64.0.0/10).
        $addr = Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($addr) {
            $bytes = ([System.Net.IPAddress]::Parse($addr.IPAddress)).GetAddressBytes(); [Array]::Reverse($bytes)
            $value = [BitConverter]::ToUInt32($bytes, 0)
            $mask = if ($addr.PrefixLength -eq 0) { [uint32]0 } else { [uint32]([math]::Pow(2, 32) - [math]::Pow(2, 32 - $addr.PrefixLength)) }
            $netBytes = [BitConverter]::GetBytes([uint32]($value -band $mask)); [Array]::Reverse($netBytes)
            $subnet = "$(([System.Net.IPAddress]$netBytes).ToString())/$($addr.PrefixLength)"
            New-NetFirewallRule -DisplayName 'VISIONASSIST VPN TCP' -Direction Inbound -Protocol TCP -LocalPort 8000,7880,7881 -Action Allow -Profile Any -RemoteAddress $subnet | Out-Null
            New-NetFirewallRule -DisplayName 'VISIONASSIST VPN UDP' -Direction Inbound -Protocol UDP -LocalPort 7882 -Action Allow -Profile Any -RemoteAddress $subnet | Out-Null
            Write-Host "Allowed the VISIONASSIST ports for VPN devices in $subnet ($($adapter.Name))" -ForegroundColor Green
        } else {
            Write-Host "Could not add the VPN rule for $($adapter.Name): it has no IPv4 address yet." -ForegroundColor Red
        }
    }
}
Write-Host 'Allowed ports 8000, 7880, 7881 (TCP) and 7882 (UDP) on Private networks and on this laptop''s mobile hotspot, local devices only.' -ForegroundColor Green
Get-NetConnectionProfile | Format-Table InterfaceAlias, Name, NetworkCategory
Read-Host 'Done. Press Enter to close'
