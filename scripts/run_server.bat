@echo off
rem Starts the lookup server. Used by the scheduled task; you can also double-click it.
rem Log: logs\server.log (rotated to server.old.log above 5 MB).
cd /d "%~dp0.."
if not exist logs mkdir logs
if exist logs\server.log for %%A in (logs\server.log) do if %%~zA GTR 5000000 move /y logs\server.log logs\server.old.log >nul
set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
set PYTHONIOENCODING=utf-8
echo [%date% %time%] starting >> logs\server.log
"%PY%" -m app.main >> logs\server.log 2>&1
echo [%date% %time%] stopped, exit code %errorlevel% >> logs\server.log
