@echo off
rem Daily copy of the database to data\backups\kho-YYYY-MM-DD.db (keeps the newest 14). Safe while the server runs.
cd /d "%~dp0.."
if not exist logs mkdir logs
set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
set PYTHONIOENCODING=utf-8
"%PY%" -m app.db backup >> logs\backup.log 2>&1
if errorlevel 1 echo [%date% %time%] BACKUP FAILED >> logs\backup.log
rem Optional off-machine copy of the photos: set KHO_BACKUP_DIR (e.g. E:\kho-backup or a Google Drive folder) and it is mirrored here too.
if defined KHO_BACKUP_DIR (
  robocopy photos "%KHO_BACKUP_DIR%\photos" /MIR /R:2 /W:5 /NFL /NDL /NJH /NJS >> logs\backup.log 2>&1
  if errorlevel 8 echo [%date% %time%] PHOTO COPY FAILED >> logs\backup.log
  robocopy data\backups "%KHO_BACKUP_DIR%\backups" /MIR /R:2 /W:5 /NFL /NDL /NJH /NJS >> logs\backup.log 2>&1
)
