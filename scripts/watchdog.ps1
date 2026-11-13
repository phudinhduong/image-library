# Keeps the lookup server up. Run every 5 minutes by the KhoAnhLan-Watchdog task (see install_tasks.ps1).
# If /healthz does not answer, it waits a little (the server may just be starting), then restarts the server
# and writes a line to logs\watchdog.log. Nothing is written while all is well.
param([int]$Port = 8000)
$root = Split-Path -Parent $PSScriptRoot
$log = Join-Path $root "logs\watchdog.log"
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
if ((Test-Path $log) -and ((Get-Item $log).Length -gt 1MB)) { Remove-Item $log }
function Say($m) { ("[{0:yyyy-MM-dd HH:mm:ss}] {1}" -f (Get-Date), $m) | Add-Content -Path $log -Encoding UTF8 }
function Healthy {
    try { (Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/healthz" -TimeoutSec 5).StatusCode -eq 200 }
    catch { $false }
}

if (Healthy) { exit 0 }
Start-Sleep -Seconds 15
if (Healthy) { exit 0 }

Say "server does not answer on port ${Port}: restarting it"
& (Join-Path $PSScriptRoot "stop_server.ps1") | Out-Null       # also kills a hung python that still holds the port
Start-ScheduledTask -TaskName "KhoAnhLan-Server"
foreach ($i in 1..30) {
    Start-Sleep -Seconds 1
    if (Healthy) { Say "server is back after $i s"; exit 0 }
}
Say "server is STILL down after the restart: look at logs\server.log"
exit 1
