@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PY=E:\tools\deltaforge\deltaforge_4\python.exe"
set "PYTHONUTF8=1"
set "OMP_NUM_THREADS=1"
set "OPENBLAS_NUM_THREADS=1"
if not exist "%PY%" (
  echo STOP: Deltaforge Python ontbreekt: "%PY%"
  exit /b 2
)
"%PY%" -c "import sys,numpy; assert sys.version_info >= (3,8)"
if errorlevel 1 exit /b 2
"%PY%" -u "%~dp0export_csv.py" %*
exit /b %ERRORLEVEL%
