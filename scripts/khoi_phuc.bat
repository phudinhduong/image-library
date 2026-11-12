@echo off
rem Restore the database from a backup.
rem   khoi_phuc.bat                       newest backup in data\backups
rem   khoi_phuc.bat data\backups\kho-2026-11-11.db
rem Stops the server, restores (the current database is kept as kho.db.before-restore-<time>), starts the server again.
cd /d "%~dp0.."
set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
set PYTHONIOENCODING=utf-8
echo Dang tat server...
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\stop_server.ps1"
"%PY%" -m app.db restore %1
if errorlevel 1 (
  echo.
  echo KHONG khoi phuc duoc. Co so du lieu hien tai khong bi thay doi.
  echo Server dang tat; bat lai bang scripts\run_server.bat hoac Start-ScheduledTask KhoAnhLan-Server.
  pause
  exit /b 1
)
powershell -NoProfile -Command "Start-ScheduledTask -TaskName KhoAnhLan-Server -ErrorAction SilentlyContinue"
echo.
echo Xong. Server dang bat lai.
pause
