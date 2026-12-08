@echo off
cd /d "%~dp0"
set "PY=E:\tools\deltaforge\deltaforge_4\python.exe"
if not exist "%PY%" exit /b 2
"%PY%" -u audit.py %*
exit /b %ERRORLEVEL%
