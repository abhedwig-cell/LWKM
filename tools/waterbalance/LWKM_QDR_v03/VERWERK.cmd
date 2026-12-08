@echo off
setlocal
cd /d "%~dp0"
set "PY=E:\tools\deltaforge\deltaforge_4\python.exe"
if not exist "%PY%" (echo Deltaforge Python ontbreekt & exit /b 2)
set PYTHONUTF8=1
set OPENBLAS_NUM_THREADS=1
set MKL_NUM_THREADS=1
"%PY%" -m unittest test_qdr test_v03
if errorlevel 1 exit /b 2
"%PY%" -u mapping_v03.py %*
exit /b %errorlevel%
