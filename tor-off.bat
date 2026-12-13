@echo off
rem Direct mode: web traffic from the stack uses your normal connection. Tor is stopped.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stack-mode.ps1" direct
echo.
pause
