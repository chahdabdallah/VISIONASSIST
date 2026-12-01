param(
    [string]$Python = ".\.venv\Scripts\python.exe"
)

$ErrorActionPreference = "Stop"

$commit = "6ddff4824372906469a7fae2dc3206c7aa4bbaee"
$expectedHash = "CD28F55FBBC1829F99D9AC9B38A16D259A22889739C8728EA877610201FEFF7B"

$baseDir = Join-Path $env:LOCALAPPDATA "VISIONASSIST"
$sourceDir = Join-Path $baseDir "YOLOX"
$checkpoint = Join-Path $baseDir "yolox_nano.pth"

$checkpointUrl = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.pth"

if (-not (Test-Path $Python)) {
    throw "Python environment not found: $Python"
}

New-Item -ItemType Directory -Force $baseDir | Out-Null

# Clone the official repository if needed.
if (-not (Test-Path (Join-Path $sourceDir ".git"))) {
    if (Test-Path $sourceDir) {
        throw "Source directory exists but is not a Git checkout: $sourceDir"
    }

    git clone https://github.com/Megvii-BaseDetection/YOLOX.git $sourceDir
    if ($LASTEXITCODE -ne 0) {
        throw "YOLOX clone failed"
    }
}

# Select the exact tested upstream commit.
git -C $sourceDir checkout --detach $commit
if ($LASTEXITCODE -ne 0) {
    throw "Unable to check out the verified YOLOX commit"
}

$actualCommit = (git -C $sourceDir rev-parse HEAD).Trim()

if ($actualCommit -ne $commit) {
    throw "YOLOX source commit mismatch"
}

Write-Host "YOLOX source verified: $actualCommit"

# Customize only the package dependency declaration.
# OpenCV is supplied by the project's opencv-contrib-python.
$dependencies = @(
    "# VISIONASSIST CPU inference-only YOLOX packaging",
    "# Upstream commit: $commit",
    "numpy==2.4.6",
    "torch==2.9.1+cpu",
    "torchvision==0.24.1+cpu",
    "loguru==0.7.3",
    "tqdm==4.70.1",
    "thop==0.1.1.post2209072238",
    "tabulate==0.10.0",
    "psutil==7.2.2",
    "pycocotools==2.0.11"
)

$utf8 = New-Object System.Text.UTF8Encoding($false)

[System.IO.File]::WriteAllLines(
    (Join-Path $sourceDir "requirements.txt"),
    [string[]]$dependencies,
    $utf8
)

# Required for YOLOX wheel building.
& $Python -m pip install "wheel==0.48.0"
if ($LASTEXITCODE -ne 0) {
    throw "Wheel installation failed"
}

# Install the pinned source without upstream optional dependencies.
& $Python -m pip install --force-reinstall --no-deps --no-build-isolation $sourceDir
if ($LASTEXITCODE -ne 0) {
    throw "YOLOX installation failed"
}

# Download the pretrained checkpoint if necessary.
if (-not (Test-Path $checkpoint)) {
    Write-Host "Downloading YOLOX-Nano checkpoint..."
    Invoke-WebRequest -Uri $checkpointUrl -OutFile $checkpoint
}

$actualHash = (Get-FileHash $checkpoint -Algorithm SHA256).Hash

if ($actualHash -ne $expectedHash) {
    throw "YOLOX checkpoint checksum mismatch. Do not use this file."
}

Write-Host "YOLOX checkpoint SHA-256: PASSED"

# Verify package imports independently of PYTHONPATH.
& $Python -c "import yolox; from yolox.exp import get_exp; print('YOLOX import: PASSED')"

if ($LASTEXITCODE -ne 0) {
    throw "YOLOX import verification failed"
}

& $Python -m pip check

if ($LASTEXITCODE -ne 0) {
    throw "Dependency compatibility check failed"
}

Write-Host ""
Write-Host "VISIONASSIST YOLOX installation: PASSED"
Write-Host "Checkpoint: $checkpoint"
Write-Host "Source: $sourceDir"