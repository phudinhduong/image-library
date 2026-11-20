@echo off
rem Reset the password of an account (asks twice, shows nothing while typing). Use it when the admin password is forgotten.
cd /d "%~dp0.."
set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
set PYTHONIOENCODING=utf-8
set /p U=Ten dang nhap (vi du admin): 
"%PY%" -m app.auth reset %U%
pause
