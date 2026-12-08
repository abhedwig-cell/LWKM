@echo off
call "%~dp0START_FRANK_LWKM_HRU.cmd" --check-only %*
exit /b %ERRORLEVEL%
