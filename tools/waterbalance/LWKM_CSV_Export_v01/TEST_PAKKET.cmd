@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PY=E:\tools\deltaforge\deltaforge_4\python.exe"
set "PYTHONUTF8=1"
"%PY%" -m unittest -v test_export_csv
exit /b %ERRORLEVEL%
