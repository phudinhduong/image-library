<#
  Installs the Windows scheduled tasks and the firewall rule for the lookup server.
  Run ONCE in an elevated PowerShell (right-click Start > Terminal (Admin)):

      powershell -ExecutionPolicy Bypass -File scripts\install_tasks.ps1

  Options:
      -Port 8000          port the server listens on (must match KHO_PORT if you changed it)
      -BackupTime 23:00   when the daily database backup runs
      -Hidden             run with no console window and start at boot even if nobody logs in
                          (default: starts when this user logs in, in a minimized window)

  Undo:  powershell -ExecutionPolicy Bypass -File scripts\install_tasks.ps1 -Remove
#>
#Requires -RunAsAdministrator
param(
    [int]$Port = 8000,
    [string]$BackupTime = "23:00",
    [switch]$Hidden,
    [switch]$Remove
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$user = "$env:USERDOMAIN\$env:USERNAME"
$names = @("KhoAnhLan-Server", "KhoAnhLan-Backup", "KhoAnhLan-Watchdog")
$ruleName = "Kho anh lan (TCP $Port)"

if ($Remove) {
    foreach ($n in $names) { Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue }
    Get-NetFirewallRule -DisplayName "Kho anh lan*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    "Removed tasks and firewall rule."
    return
}

# --- server ---
if ($Hidden) {
    $trigger   = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
    $action    = New-ScheduledTaskAction -Execute (Join-Path $PSScriptRoot "run_server.bat") -WorkingDirectory $root
} else {
    $trigger   = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    # start /min keeps the black window out of the way, /wait keeps the task "running" so it can be restarted on failure
    $action    = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c start `"Kho anh lan`" /min /wait `"$(Join-Path $PSScriptRoot 'run_server.bat')`"" -WorkingDirectory $root
}
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $names[0] -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description "Kho anh chau lan: web server (port $Port)" -Force | Out-Null

# --- daily backup ---
$bAction  = New-ScheduledTaskAction -Execute (Join-Path $PSScriptRoot "backup.bat") -WorkingDirectory $root
$bTrigger = New-ScheduledTaskTrigger -Daily -At $BackupTime
$bPrincipal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $names[1] -Action $bAction -Trigger $bTrigger -Principal $bPrincipal `
    -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries) `
    -Description "Kho anh chau lan: daily database backup" -Force | Out-Null

# --- watchdog: every 5 minutes, restart the server if it does not answer ---
$wAction = New-ScheduledTaskAction -Execute "powershell.exe" -WorkingDirectory $root `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $PSScriptRoot 'watchdog.ps1')`" -Port $Port"
$wTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$wPrincipal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $names[2] -Action $wAction -Trigger $wTrigger -Principal $wPrincipal `
    -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 3)) `
    -Description "Kho anh chau lan: restarts the server when it stops answering" -Force | Out-Null

# --- firewall: only on the network card that reaches the shop network, only from that subnet ---
# (works whether Windows calls the wifi Public or Private; other cards such as a VPN stay closed)
$alias = Find-NetRoute -RemoteIPAddress 10.255.255.255 | Where-Object InterfaceAlias |
    Select-Object -First 1 -ExpandProperty InterfaceAlias
if (-not $alias) { throw "Could not find the network card of the shop network." }
Get-NetFirewallRule -DisplayName "Kho anh lan (TCP*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule   # keeps the Tailscale rule
New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port `
    -Action Allow -Profile Any -InterfaceAlias $alias -RemoteAddress LocalSubnet | Out-Null
"Firewall: port $Port open for $alias, local subnet only."

Start-ScheduledTask -TaskName $names[0]
$up = $false
foreach ($i in 1..15) {
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { $up = $true; break }
    Start-Sleep -Seconds 1
}
if ($up) { "OK: the server is listening on port $Port." }
else { Write-Warning "The server is NOT listening on port $Port yet. Look at logs\server.log. If you used -Hidden, run this script again without it." }
"Installed. Server task: $((Get-ScheduledTask -TaskName $names[0]).State)"
"Staff address: see the first line of logs\server.log (http://<ip>:$Port)"
