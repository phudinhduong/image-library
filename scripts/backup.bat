@echo off
rem Daily copy of the database to data\backups\kho-YYYY-MM-DD.db (keeps the newest 14). Safe while the server runs.
cd /d "%~dp0.."
if not exist logs mkdir logs
set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
set PYTHONIOENCODING=utf-8
"%PY%" -m app.db backup >> logs\backup.log 2>&1
if errorlevel 1 echo [%date% %time%] BACKUP FAILED >> logs\backup.log
