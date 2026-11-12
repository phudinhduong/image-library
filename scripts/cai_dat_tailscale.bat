@echo off
rem Double-click AFTER installing Tailscale on this PC: opens port 8000 to your Tailscale devices only.
rem Windows asks for permission (UAC): click Yes. Output is also written to logs\install.log.
cd /d "%~dp0.."
if not exist logs mkdir logs
net session >nul 2>&1
if %errorlevel% neq 0 (
  echo [%date% %time%] tailscale: asking for admin rights >> logs\install.log
  echo Dang xin quyen quan tri, hay bam Yes trong hop thoai Windows...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
echo [%date% %time%] tailscale: running as admin >> logs\install.log
powershell -NoProfile -ExecutionPolicy Bypass -Command "& 'scripts\allow_tailscale.ps1' *>&1 | Tee-Object -FilePath 'logs\install.log' -Append"
echo [%date% %time%] tailscale: finished, exit code %errorlevel% >> logs\install.log
echo.
echo Xong. Dia chi cho Javis nam o dong "Javis can use" phia tren.
pause
