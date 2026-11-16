@echo off
rem Set or change the owner password (asks twice, shows nothing while typing).
cd /d "%~dp0.."
set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
set PYTHONIOENCODING=utf-8
"%PY%" -m app.auth
pause
