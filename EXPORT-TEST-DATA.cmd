@echo off
rem Read-only: exports question timings and answers for the test-results report.
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\export_test_data.py"
echo.
pause
