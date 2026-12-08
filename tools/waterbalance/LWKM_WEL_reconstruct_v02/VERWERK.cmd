@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0verwerk.ps1" %*
exit /b %errorlevel%
