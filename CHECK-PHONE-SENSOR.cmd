@echo off
rem Read-only: saves the connected phone model and its motion-sensor range.
set "ADB=%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"
if not exist "%ADB%" set "ADB=adb"
set "OUT=%~dp0.local\diag\phone-sensor.txt"
if not exist "%~dp0.local\diag" mkdir "%~dp0.local\diag"
"%ADB%" devices > "%OUT%"
echo == model >> "%OUT%"
"%ADB%" shell getprop ro.product.model >> "%OUT%"
echo == accelerometer >> "%OUT%"
"%ADB%" shell dumpsys sensorservice | findstr /i "accel" >> "%OUT%"
echo Saved to %OUT%
pause
