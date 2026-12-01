@echo off
rem Double-click to apply the VISIONASSIST memory tuning (Ollama + Docker/WSL cap).
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\tune-memory.ps1"
echo.
echo Done. Log: %~dp0.local\logs\tune-memory.log
timeout /t 15
