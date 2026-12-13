@echo off
rem Tor mode: all web traffic from the stack goes through Tor, and only through Tor.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stack-mode.ps1" tor
echo.
pause
