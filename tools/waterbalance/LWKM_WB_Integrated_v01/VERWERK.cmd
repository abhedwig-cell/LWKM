@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PY=E:\tools\deltaforge\deltaforge_4\python.exe"
set "PYTHONUTF8=1"
if not exist "%PY%" (
  echo STOP: De eerder gebruikte Deltaforge Python ontbreekt: "%PY%"
  exit /b 2
)
"%PY%" -c "import sys,numpy; assert sys.version_info >= (3,8), 'Python 3.8 of nieuwer vereist'; print(sys.version); print('NumPy',numpy.__version__)"
if errorlevel 1 exit /b 2
"%PY%" -u "%~dp0test_run.py"
if errorlevel 1 exit /b 2
"%PY%" -u "%~dp0run.py" %*
exit /b %ERRORLEVEL%
