<#
  Opens the server port to devices in your Tailscale network (for an AI assistant outside the shop).
  Install Tailscale on this PC first (tailscale.com) and sign in. Then run as admin, or double-click
  scripts\cai_dat_tailscale.bat.

  Only addresses 100.64.0.0/10 arriving on the Tailscale network card are allowed; the internet stays closed.
  Undo:  powershell -ExecutionPolicy Bypass -File scripts\allow_tailscale.ps1 -Remove
#>
#Requires -RunAsAdministrator
param([int]$Port = 8000, [switch]$Remove)
$ErrorActionPreference = "Stop"
Get-NetFirewallRule -DisplayName "Kho anh lan Tailscale*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if ($Remove) { "Removed the Tailscale firewall rule."; return }

$ts = Get-NetAdapter -ErrorAction SilentlyContinue |
    Where-Object { $_.InterfaceDescription -like "*Tailscale*" -or $_.Name -like "*Tailscale*" } | Select-Object -First 1
if (-not $ts) {
    throw "Tailscale is not installed or not connected on this PC. Install it from tailscale.com, sign in, then run this again."
}
New-NetFirewallRule -DisplayName "Kho anh lan Tailscale (TCP $Port)" -Direction Inbound -Protocol TCP -LocalPort $Port `
    -Action Allow -Profile Any -InterfaceAlias $ts.Name -RemoteAddress 100.64.0.0/10 | Out-Null
"Firewall: port $Port open on '$($ts.Name)' for Tailscale devices only."
$ip = (Get-NetIPAddress -InterfaceAlias $ts.Name -AddressFamily IPv4 -ErrorAction SilentlyContinue | Select-Object -First 1).IPAddress
if ($ip) { "Javis can use: http://$($ip):$Port   (with an API key from the /cau-hinh-api page)" }
