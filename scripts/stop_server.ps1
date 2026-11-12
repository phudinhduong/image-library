# Stops the lookup server: the scheduled task AND the python process it started
# (stopping only the task leaves python running and the port busy).
# Start it again with:  Start-ScheduledTask -TaskName KhoAnhLan-Server   (or scripts\run_server.bat)
Stop-ScheduledTask -TaskName "KhoAnhLan-Server" -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -like '*app.main*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Seconds 2
if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
    Write-Warning "Something still listens on port 8000."
    exit 1
}
"Server stopped."
