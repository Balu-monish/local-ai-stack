@echo off
rem One-click installer for the local AI stack. Extra options can be passed through, e.g.:
rem   install.bat -InstallDir E:\AI -WithAbliterated -Rebrand
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
