@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
title Runbook Werkzeuge

rem Release: app\ next to this starter. Working copy: Windows\ next to app\.
set "POE2_APP=%~dp0app"
if not exist "%POE2_APP%\poe2_werkzeuge.py" set "POE2_APP=%~dp0..\app"
if not exist "%POE2_APP%\poe2_werkzeuge.py" (
    echo Erst im Explorer auf "Alle extrahieren" klicken.
    echo Dann "Runbook Werkzeuge starten" aus dem entpackten Ordner oeffnen.
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0werkzeuge-python.ps1" -AppDirectory "%POE2_APP%"
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
