# Checks, builds and installs the VISIONASSIST phone app on the phone
# connected by USB. Each step must pass before the next one starts, so a
# problem stops the script BEFORE anything is installed on the phone.
# Installing with "adb install -r" keeps the app's saved pairing.

param([switch]$InstallOnly)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$mobile = Join-Path $root 'mobile'
$logDir = Join-Path $root '.local\logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
Start-Transcript -Path (Join-Path $logDir 'update-phone-app.log') -Force | Out-Null

function Stop-WithMessage($message) {
    Write-Host ''
    Write-Host "STOPPED: $message" -ForegroundColor Red
    Write-Host 'Nothing was installed on the phone. The old app is still there.' -ForegroundColor Yellow
    Stop-Transcript | Out-Null
    Read-Host 'Press Enter to close'
    exit 1
}

function Invoke-Step($number, $title, [scriptblock]$command) {
    Write-Host ''
    Write-Host "[$number/6] $title" -ForegroundColor Cyan
    # Echo every line so the log file also records the tool's own messages.
    & $command 2>&1 | ForEach-Object { Write-Host "$_" }
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage "$title failed (see the messages above)." }
}


$flutter = Join-Path $env:USERPROFILE 'develop\flutter\bin\flutter.bat'
if (-not (Test-Path -LiteralPath $flutter)) { Stop-WithMessage "Flutter was not found at $flutter" }

$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
if (-not (Test-Path -LiteralPath $adb)) { $adb = 'adb' }

Set-Location -LiteralPath $mobile

Invoke-Step 1 'Checking that the phone is connected' {
    $devices = & $adb devices | Select-String -Pattern "`tdevice$"
    if (-not $devices) {
        Write-Host 'No phone found. Unlock it, allow USB debugging on the phone, then run this again.' -ForegroundColor Yellow
        $global:LASTEXITCODE = 1
    } else {
        Write-Host "Phone found: $($devices[0].Line.Split("`t")[0])"
        $global:LASTEXITCODE = 0
    }
}
$apk = Join-Path $mobile 'build\app\outputs\flutter-apk\app-debug.apk'
if ($InstallOnly) {
    if (-not (Test-Path -LiteralPath $apk)) { Stop-WithMessage 'No built app found. Run UPDATE-PHONE-APP.cmd first.' }
    Write-Host "Using the app built at $((Get-Item -LiteralPath $apk).LastWriteTime)"
} else {
    Invoke-Step 2 'Getting packages' { & $flutter pub get }
    Invoke-Step 3 'Checking the code' { & $flutter analyze --no-fatal-infos --no-fatal-warnings }
    Invoke-Step 4 'Running the app tests' { & $flutter test }
    # The phone already has a build with version code 2005, and Android refuses
    # to install a lower one. A date-based code (yyMMddHH, e.g. 26111703) is
    # always higher and keeps growing with every later build.
    $buildNumber = Get-Date -Format 'yyMMddHH'
    # Debug build, like the app that was tested before: Android only allows the
    # plain-http answer audio (http://<laptop>:8000) in debug builds.
    Invoke-Step 5 "Building the app (version code $buildNumber)" { & $flutter build apk --debug --build-number $buildNumber }
}
Invoke-Step 6 'Installing on the phone (keeps the pairing)' {
    & $adb install -r $apk
}

Write-Host ''
Write-Host 'DONE. Open VISIONASSIST on the phone.' -ForegroundColor Green
Stop-Transcript | Out-Null
Read-Host 'Press Enter to close'
