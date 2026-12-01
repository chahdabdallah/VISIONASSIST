@echo off
rem Installs the already-built phone app over USB (no rebuild).
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update-phone-app.ps1" -InstallOnly
