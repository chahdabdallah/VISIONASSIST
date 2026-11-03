param(
    [string]$PythonLauncher = "py",
    [switch]$SkipModelSmokes
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $root
$venv = Join-Path $root '.venv_issue17_check'
$python = Join-Path $venv 'Scripts\python.exe'
$logDir = Join-Path $env:LOCALAPPDATA 'VISIONASSIST\issue17-evidence'
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir ('clean-install-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')

function RunStep([string]$Name, [string]$Executable, [string[]]$Arguments) {
    Write-Host "`n=== $Name ===" -ForegroundColor Cyan
    "=== $Name ===" | Out-File -FilePath $log -Append -Encoding utf8
    # Windows PowerShell 5.1 wraps native stderr as NativeCommandError.
    # Do not let that stop the installer before we can inspect its exit code.
    $previousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $Executable @Arguments 2>&1 | Tee-Object -FilePath $log -Append
        $stepExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($stepExitCode -ne 0) { throw "$Name failed (exit $stepExitCode). Evidence: $log" }
}
if (Test-Path $venv) { throw "Verification venv already exists: $venv. Rename or remove it manually first; the script will not delete existing files." }
try {
    RunStep 'Create independent Python 3.11 venv' $PythonLauncher @('-3.11','-m','venv',$venv)
    RunStep 'Confirm interpreter' $python @('-c','import sys; assert sys.version_info[:2] == (3,11); print(sys.version)')
    RunStep 'Install wheel' $python @('-m','pip','install','wheel==0.48.0')
    RunStep 'Install CPU PyTorch' $python @('-m','pip','install','torch==2.9.1+cpu','torchvision==0.24.1+cpu','--index-url','https://download.pytorch.org/whl/cpu')
    RunStep 'Install pinned vision dependencies' $python @('-m','pip','install','-r','vision\requirements.txt')
    RunStep 'Verify complete pinned snapshot' $python @('-m','pip','install','-r','vision\requirements.lock.txt')
    RunStep 'Install verified YOLOX and checkpoint' 'powershell.exe' @('-NoProfile','-ExecutionPolicy','Bypass','-File','vision\scripts\install_yolox.ps1','-Python',$python)
    RunStep 'Verify dependency consistency' $python @('-m','pip','check')
    RunStep 'Verify 51 foundation tests' $python @('-m','pytest','vision\tests','-q')
    RunStep 'Verify independent service imports' $python @('-c','import torch; import cv2, paddle; import yolox; import livekit.rtc; import psycopg; import sqlalchemy; import alembic; import sentence_transformers; print(True)')
    if (-not $SkipModelSmokes) {
        RunStep 'Multilingual embeddings real inference' $python @('-m','vision.tests.smoke_embeddings')
        RunStep 'Local LiveKit frame smoke test' $python @('-m','vision.tests.smoke_livekit')
    }
    'CLEAN INSTALL: PASSED' | Tee-Object -FilePath $log -Append
    Write-Host "Evidence log: $log" -ForegroundColor Green
} catch {
    'CLEAN INSTALL: NOT PASSED' | Out-File -FilePath $log -Append -Encoding utf8
    Write-Host "Evidence log: $log" -ForegroundColor Yellow
    throw
}
