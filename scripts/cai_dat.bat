@echo off
rem Double-click to install the scheduled tasks and the firewall rule (see README.md, section 3).
rem Windows asks for permission (UAC): click Yes. Everything is also written to logs\install.log.
cd /d "%~dp0.."
if not exist logs mkdir logs
net session >nul 2>&1
if %errorlevel% neq 0 (
  echo [%date% %time%] asking for admin rights >> logs\install.log
  echo Dang xin quyen quan tri, hay bam Yes trong hop thoai Windows...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
echo [%date% %time%] running as admin >> logs\install.log
powershell -NoProfile -ExecutionPolicy Bypass -Command "& 'scripts\install_tasks.ps1' *>&1 | Tee-Object -FilePath 'logs\install.log' -Append"
echo [%date% %time%] finished, exit code %errorlevel% >> logs\install.log
echo.
echo Xong. Neu co loi mau do o tren, cu bao cho nguoi phat trien (da ghi vao logs\install.log).
pause
