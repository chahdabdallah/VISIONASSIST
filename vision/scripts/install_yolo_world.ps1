[CmdletBinding()]
param(
    [string]$Python = ".\.venv\Scripts\python.exe",
    [string]$ModelPath = "$env:LOCALAPPDATA\VISIONASSIST\yolov8s-worldv2.pt",
    [switch]$IncludeTextEncoder
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Python executable not found: $Python"
}

$modelDirectory = Split-Path -Parent $ModelPath
New-Item -ItemType Directory -Force -Path $modelDirectory | Out-Null

# The pinned runtime supplies YOLOWorld. Use the already-reviewed
# opencv-contrib-python installation rather than allowing pip to add a second,
# incompatible cv2 provider.
& $Python -m pip install --no-deps "ultralytics==8.4.208" "ultralytics-thop==2.2.5"
if ($LASTEXITCODE -ne 0) { throw "ultralytics installation failed" }

# Download through Ultralytics once during explicit setup, then move the model
# into the private user-local location used by worker configuration.  The worker
# itself never downloads weights while it is handling a live session.
$downloadCode = @"
from pathlib import Path
import shutil
from ultralytics import YOLOWorld
target = Path(r'''$ModelPath''')
model = YOLOWorld('yolov8s-worldv2.pt')
source = Path(model.ckpt_path if hasattr(model, 'ckpt_path') else model.model.pt_path)
if source.resolve() != target.resolve():
    shutil.copy2(source, target)
print(target)
"@
& $Python -c $downloadCode
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $ModelPath)) {
    throw "YOLO-World model download failed"
}

$digest = (Get-FileHash -Algorithm SHA256 -LiteralPath $ModelPath).Hash
if (-not $IncludeTextEncoder) {
    Write-Host "Detector checkpoint installed."
    Write-Host "To enable prompted labels such as door, run this script again with -IncludeTextEncoder."
    Write-Host "The required CLIP text encoder is about 338 MB and is downloaded once."
    exit 0
}

& $Python -c "from ultralytics import YOLOWorld; m=YOLOWorld(r'$ModelPath'); m.set_classes(['door','stairs','elevator']); print('YOLO-World runtime: PASSED')"
if ($LASTEXITCODE -ne 0) { throw "YOLO-World text-encoder installation or runtime verification failed" }

Write-Host "YOLO-World checkpoint: $ModelPath"
Write-Host "YOLO-World checkpoint SHA-256: $digest"
Write-Host "VISIONASSIST YOLO-World installation: PASSED"
