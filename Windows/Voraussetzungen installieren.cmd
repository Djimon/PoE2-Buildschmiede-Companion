@echo off
setlocal DisableDelayedExpansion
title Buildschmiede Runbook - Voraussetzungen
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0companion-python.ps1" -Install
set "result=%errorlevel%"
echo.
pause
exit /b %result%
