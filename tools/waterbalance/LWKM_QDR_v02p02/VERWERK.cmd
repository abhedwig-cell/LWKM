@echo off
setlocal
cd /d "%~dp0"
set "PY=E:\tools\deltaforge\deltaforge_4\python.exe"
set PYTHONUTF8=1
set OPENBLAS_NUM_THREADS=1
set MKL_NUM_THREADS=1
set OMP_NUM_THREADS=1
if not exist "%PY%" (
  echo STOP: Deltaforge Python niet gevonden: "%PY%"
  exit /b 2
)
"%PY%" -u test_qdr.py
if errorlevel 1 exit /b 2
"%PY%" -u qdr.py %*
exit /b %ERRORLEVEL%
