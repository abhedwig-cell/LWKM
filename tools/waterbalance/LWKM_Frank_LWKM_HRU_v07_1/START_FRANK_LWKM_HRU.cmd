@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PY=E:\tools\deltaforge\deltaforge_4\python.exe"
set "PYTHONUTF8=1"
if not exist "%PY%" (
  echo STOP: de eerder gebruikte Deltaforge Python ontbreekt: "%PY%"
  exit /b 2
)
"%PY%" -c "import sys, numpy; assert sys.version_info >= (3, 8), 'Python 3.8 of nieuwer vereist'"
if errorlevel 1 (
  echo STOP: Python of NumPy is niet beschikbaar in de bestaande Deltaforge-omgeving.
  exit /b 2
)
"%PY%" -u "%~dp0frank_lwkm_hru.py" %*
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo De verwerking is gestopt. De bestaande v06-tabel is niet overschreven.
exit /b %RESULT%
