@echo off
rem Double-click to update the installed launcher from this repo (see scripts\update.ps1)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update.ps1" %*
pause
