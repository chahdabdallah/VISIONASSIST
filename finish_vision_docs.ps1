# VISIONASSIST Member 2 / Issue 17: documentation consolidation
# Run from repository root in Windows PowerShell 5.1 or later.
$ErrorActionPreference = 'Stop'
if (!(Test-Path 'vision\config\settings.py') -or !(Test-Path 'vision\scripts\install_yolox.ps1')) {
    throw 'Run this script from the VISIONASSIST repository root, after creating vision/scripts/install_yolox.ps1.'
}
$enc = New-Object System.Text.UTF8Encoding($false)
function Write-Utf8NoBom([string]$RelativePath, [string]$Content) {
    $dest = Join-Path (Get-Location) $RelativePath
    $dir = Split-Path $dest -Parent
    if (!(Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
    [System.IO.File]::WriteAllText($dest, $Content.Trim() + "`r`n", $enc)
    Write-Host "Written: $RelativePath"
}

# Backup the existing README, which contains a pasted PowerShell here-string.
$readme = 'vision\README.md'
if (Test-Path $readme) {
    $backup = Join-Path $env:TEMP ('vision-readme-before-docs-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.md')
    Copy-Item $readme $backup
    Write-Host "Existing README backup: $backup"
}

$readmeText = @'
# VISIONASSIST — Vision Processing Foundation (Member 2)

This folder contains the **Sprint 1 foundation**, not production OCR, detection, video streaming, retrieval or database service implementations. Those services are separate sprint tasks. Unimplemented services must raise explicit not-ready errors rather than simulate success.

## Verified development platform

- Windows x64; Python 3.11.9; CPU-only Intel Core Ultra 7 155U and 16 GB RAM (no NVIDIA CUDA).
- Tested packages and versions: `requirements.txt` (direct dependencies), `requirements.lock.txt` (pip snapshot, excluding locally installed YOLOX).
- PostgreSQL 16 with pgvector server extension 0.8.7; Python pgvector 0.5.1, psycopg 3.3.6, SQLAlchemy 2.1.6, Alembic 1.20.1.
- Do not assume other operating systems or GPUs have been verified.

## Installation (Windows PowerShell, from repository root)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install "wheel==0.48.0"
.\.venv\Scripts\python.exe -m pip install "torch==2.9.1+cpu" "torchvision==0.24.1+cpu" --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install "paddlepaddle==3.2.0"
.\.venv\Scripts\python.exe -m pip install -r vision\requirements.txt
powershell -ExecutionPolicy Bypass -File vision\scripts\install_yolox.ps1
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest vision\tests -q
```

**Important:** This is a proposed repeatable sequence, not yet demonstrated from a completely clean machine or venv. PyTorch uses the CPU wheel index. PaddlePaddle CPU wheel availability and dependency resolution may depend on platform; document any required official index in the clean-checkout validation. Installing into an existing environment is not a clean-install test. Avoid `pip install` of upstream YOLOX dependencies without review; `opencv-contrib-python` is the single permitted `cv2` provider.

The YOLOX script checks out upstream commit `6ddff4824372906469a7fae2dc3206c7aa4bbaee`, customizes only the inference dependency declaration (UTF-8 without BOM), installs the package, downloads the upstream Nano checkpoint and verifies its SHA-256 digest `CD28F55FBBC1829F99D9AC9B38A16D259A22889739C8728EA877610201FEFF7B`. Models are stored outside the repository, under `%LOCALAPPDATA%\VISIONASSIST`. Its complete download-and-install path has not yet been retested cleanly.

## Configuration

See `vision/.env.example` for **placeholder values only**. Supply actual settings as **process environment variables** (the settings module reads `os.getenv`; it does not automatically load `.env` files). In PowerShell set each value using `$env:VISION_DATABASE_URL = '...'` etc. Never commit secrets or room tokens. Member 3 owns production database credentials, LiveKit credentials and session authorization. Member 1 owns video publication and track conventions.

The local test used a PostgreSQL 16 instance on port **5433**, not the example's generic default port. `visionassist_test` is a standalone verification database, not the planned shared application database. Do not hardcode local addresses into source modules.

The verified embedding model is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, which produces **384-dimensional** vectors. pgvector storage schemas and API evidence identifiers require Member 3 agreement.

OCR verification used PaddleOCR 3.2.0 with `PP-OCRv5_mobile_det` and `en_PP-OCRv5_mobile_rec` / `latin_PP-OCRv5_mobile_rec`; these are not yet wired into an implemented OCR service. YOLOX verification used **YOLOX-Nano**, not Tiny.

## Modules and responsibilities

- `config/settings.py`: environment parsing, validation and structured logging.
- `storage/models.py`, `interfaces.py`: internal frame, OCR, detection, storage and retrieval contracts.
- `ingestion/frame_buffer.py`: bounded async queue and drop-oldest behavior.
- `ingestion/livekit_subscriber.py`: future LiveKit track subscriber contract, not a connected production subscriber.
- `selection/`, `enhancement/`, `ocr/`, `detection/`, `embeddings/`, `retrieval/`, `storage/repository.py`: independent service placeholders for later sprints.
- `worker.py`: worker startup/shutdown state skeleton; it does not yet run a real processing pipeline.
- `tests/`: unit tests and separately invoked manual smoke scripts.

Details: `docs/vision/architecture.md` and `docs/testing/m2-w1-vision-compatibility.md`.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest vision\tests -q
.\.venv\Scripts\python.exe -m vision.tests.smoke_livekit
```

`smoke_database.py` prompts for an authorized PostgreSQL password; inspect its user, host, port and database before running. It was tested against localhost port 5433. Do not put credentials into tests or Git.

Performance timings and inference evidence are recorded in the compatibility report; they are single-device demonstrations, not production service-level guarantees. LiveKit room connection and actual camera frames remain unverified.

## Source control

Do not commit `.venv/`, actual `.env`, images or model binaries, downloaded YOLOX source, runtime caches or generated inference outputs. Coordinate shared schema changes with Members 1 and 3. Open a feature PR against `develop` after review; do not push to `develop` or `main` directly.
'@
Write-Utf8NoBom $readme $readmeText

# Align *example and default* model identifiers with the tested models.
$envSample = 'vision\.env.example'
$envText = [System.IO.File]::ReadAllText((Join-Path (Get-Location) $envSample))
$envText = $envText.Replace('VISION_PADDLEOCR_MODEL=PP-OCRv4', 'VISION_PADDLEOCR_MODEL=PP-OCRv5_mobile_det')
$envText = $envText.Replace('VISION_YOLOX_CHECKPOINT=vision/models/yolox_tiny.pth', 'VISION_YOLOX_CHECKPOINT=vision/models/yolox_nano.pth')
Write-Utf8NoBom $envSample $envText

$settingsFile = 'vision\config\settings.py'
$settings = [System.IO.File]::ReadAllText((Join-Path (Get-Location) $settingsFile))
$settings = $settings.Replace('"PP-OCRv4"', '"PP-OCRv5_mobile_det"')
$settings = $settings.Replace('"vision/models/yolox_tiny.pth"', '"vision/models/yolox_nano.pth"')
Write-Utf8NoBom $settingsFile $settings

$arch = @'
# Vision subsystem architecture — Sprint 1 foundation

## Scope and status

Member 2 owns the standalone Python image-processing worker foundation. This issue creates contracts, configuration, a bounded frame queue, test fixtures and lifecycle scaffolding. It does **not** claim implemented LiveKit room ingestion, quality scoring, enhancement, OCR service, YOLOX service, embedding service, retrieval service or persistence. These are separate implementation tickets.

## Planned pipeline

```text
Member 1: Android camera / LiveKit publisher
                 |
                 v
Member 2: LiveKit subscriber [STUB]
                 |
          FrameCandidate (UUID session, UTC received time, numpy image, track source)
                 |
          bounded FrameBuffer [IMPLEMENTED]
                 |
          frame selection [STUB] -> enhancement [STUB]
                 |                     |
                 +-> OCR [STUB] <------+-> YOLOX detection [STUB]
                 |                           |
                 +-----------> multilingual embeddings [STUB]
                                         |
                              retrieval / persistence [STUB]
                                         |
Member 3: PostgreSQL+pgvector infrastructure, FastAPI, auth, sessions, room tokens
                                         |
                         AI assistant / dashboard integration
```

Independent smoke tests verified individual runtimes using synthetic samples and an official test photograph. They are **not** connected through the stubbed application pipeline.

## Contracts

All session and frame identifiers are UUIDs. Timestamps are timezone-aware UTC; actual camera capture time is preferred, otherwise document use of reception-time fallback. `en` and `fr` are OCR language codes. Stable frame identifiers link detections, OCR content and future retrieval evidence. Align external schemas with Member 3 before persisting or publishing these objects.

- `FrameCandidate`: `session_id`, `received_at`, image, width, height, `source_participant`, `track_sid`.
- `SelectedFrame`: `frame_id`, `session_id`, `captured_at`, image, optional quality metrics.
- `OCRResult`: raw and normalized text, confidence, bounding box and optional language.
- `DetectionResult`: label, confidence, bounding box, model identifier.
- `FrameRecord`: frame and session IDs, capture time, protected server-side image path, dimensions and processing status.
- Service ABCs are in `vision/interfaces.py`; implementations are intentionally independent of storage and FastAPI.

## Configuration and security

`VisionSettings.from_env()` reads required database URL, LiveKit URL and worker identity and validates queue capacity, sampling frequency, language codes, detection threshold, logging level and device choice. A `.env.example` is documentation, **not** a file auto-loader. No database passwords, LiveKit signing keys or participant tokens belong in source or logs. Member 3 controls credentials and authorization; use server-side protected paths for image storage and apply retention policies in later persistence tasks.

## Concurrency and lifecycle

`FrameBuffer` is bounded and drops the oldest frame when capacity is exceeded, so a slow inference worker does not accumulate an unlimited queue. `VisionWorker` has created/starting/running/stopping/stopped states, configures logging during normal entry-point startup, and closes its buffer on shutdown. Current `RUNNING` state means the **lifecycle skeleton** started; it does not mean a LiveKit session or model is running. Model weights are not downloaded on unit-test imports. Integration must add track detach handling, cancellation, backpressure observability and blocking inference isolation in later work.

## Ownership / integration review pending

- **Member 1**: confirmed camera publication and video track codec/format, room conventions, connection testing and reconnect behavior.
- **Member 3**: authenticated session lifecycle, room token issuance, session/frame schemas, `VECTOR(384)` column, evidence paths, retention and migration ownership.
- **Member 2**: numpy image format, UUID/UTC conversions, OCR language codes, bounding boxes, errors, queue semantics and worker contracts.

Cross-member agreement is **pending** until explicitly reviewed by teammates. No shared FastAPI, Android, React or database infrastructure files were modified by this documentation generator.

## Known limitations

Windows CPU was tested, not GPU or deployment server. Native LiveKit RGBA-to-RGB24 `.convert()` failed; an explicit NumPy/OpenCV conversion passed. Importing `paddle` before `torch` caused a Windows native DLL load failure (`WinError 127`); importing torch first worked in the tested process. Plan process isolation if this conflict reappears. PostgreSQL 16 and pgvector were verified in a separate test database on local port 5433; do not infer the deployment port.
'@
Write-Utf8NoBom 'docs\vision\architecture.md' $arch

$compat = @'
# Member 2 / W1-T1 — Vision compatibility verification

**Scope:** Actual Windows CPU development machine, Python 3.11.9, Intel Core Ultra 7 155U, 16 GB RAM, no NVIDIA GPU. Model/runtime smoke tests were performed manually; unit tests were executed with pytest. This is **compatibility evidence**, not completed production services or statistical quality benchmarking.

## Verified components

| Component | Versions / identifiers | Evidence and result |
|---|---|---|
| Python / tests | 3.11.9; pytest 8.4.2; pytest-asyncio 0.26.0 | 47/47 unit tests pass; no live services required |
| NumPy / OpenCV | NumPy 2.4.6; opencv-contrib-python 4.10.0.84 | Image conversions and resizing passed; single OpenCV provider |
| PyTorch / torchvision | 2.9.1+cpu / 0.24.1+cpu | CPU tensor ops and compiled NMS passed; CUDA unavailable |
| Paddle runtime / OCR | paddlepaddle 3.2.0; paddleocr 3.2.0; paddlex 3.2.1 | Synthetic English `EMERGENCY EXIT` and French `ENTRÉE RÉSERVÉE` both recognized; PP-OCRv5 mobile detector and language-specific mobile recognizers |
| Object detection | YOLOX 0.3.0 source commit `6ddff4824372906469a7fae2dc3206c7aa4bbaee`; pretrained YOLOX-Nano checkpoint | Official `dog.jpg`: dog 85.5%, bicycle 80.3%, car 79.8%, annotated boxes visually checked; measured infer time 0.2188 s for one run |
| Sentence embeddings | sentence-transformers 6.2.0; transformers 5.21.0; model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | (3,384) embeddings; English–French similarity ~0.973 for matching door phrases; 3-text inference ~0.983 s after model loaded |
| LiveKit | livekit 1.1.21 | RTC imports and local 640x480 RGBA frame creation passed; NumPy/OpenCV conversions to RGB/BGR (480,640,3), 921600 RGB bytes |
| Database clients | psycopg/psycopg-binary 3.3.6; SQLAlchemy 2.1.6; pgvector Python 0.5.1; Alembic 1.20.1 | Python connections and 384-D pgvector binding verified |
| Database server | PostgreSQL 16; pgvector extension 0.8.7 | Dedicated `visionassist_test` DB on localhost:5433; cosine distances 0.0000, 0.0061, 1.0000 ordered correctly |
| Dependency resolution | customized inference-only YOLOX distribution; wheel 0.48.0 | `pip check`: no broken requirements; 47 tests passed after installation |

## Model selections and resources

- **PaddleOCR:** Tested `PP-OCRv5_mobile_det`, `en_PP-OCRv5_mobile_rec`, `latin_PP-OCRv5_mobile_rec`. Sample sign warm detections ~0.48–0.49 s, first run ~1.01–1.10 s; model initialization varies with caching. Earlier server-det OCR tests took ~10–11 seconds per sample on CPU. These times are preliminary, not general throughput claims.
- **YOLOX:** `yolox_nano.pth` from `https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.pth`; SHA-256 `CD28F55FBBC1829F99D9AC9B38A16D259A22889739C8728EA877610201FEFF7B`; observed download file ~7.7 MB; YOLOX demo summary 0.91M parameters, 1.11 GFLOPs; standard test image and threshold 0.25. Source release commit is pinned separately.
- **Embeddings:** Hugging Face model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 features). Initial load/download observation included approximately 694 seconds for model download and loading combined; this is not cached initialization latency. Record exact future checkpoint revision/hash before deployment.
- **Hardware:** CPU-only inference successfully demonstrated; 16 GB installed system RAM. Peak per-model process RAM was **not measured** and remains a performance-verification gap. Models are not committed.

## Compatibility incidents and resolutions

1. On Windows, `import paddle` followed by `import torch` caused `WinError 127` loading `torch\\lib\\shm.dll`. Importing `torch` before `paddle` worked. This is an observed ordering workaround, not proof of robust combined runtime behavior. Reassess isolation in later work.
2. LiveKit native `.convert(RGB24)` from RGBA was rejected by SDK (`rgba to Rgb24 is not supported`). Converting `VideoFrame.data` with NumPy and OpenCV passed; actual incoming room tracks are untested.
3. YOLOX upstream metadata declares extra training/export packages and `opencv-python` although `opencv-contrib-python` supplies the runtime `cv2` implementation. To avoid simultaneous providers, the pinned upstream YOLOX Python source is installed with an **explicit custom inference-only dependency manifest**; this is not the unmodified upstream package. The script is `vision/scripts/install_yolox.ps1`.
4. Windows PowerShell 5.1 `Set-Content -Encoding UTF8` introduced a UTF-8 BOM that broke YOLOX `setup.py` dependency parsing. Rewriting as UTF-8 **without BOM** resolved the error. Installing wheel 0.48.0 resolved `invalid command bdist_wheel`.
5. Database connection to port **5432** initially failed authentication; pgAdmin showed the intended PostgreSQL 16 connection uses port **5433**. The same credentials worked on 5433. The other 5432 endpoint must not be assumed to be the project DB.

## Reproducibility

- `vision/requirements.txt` holds exact *direct* pins. `vision/requirements.lock.txt` contains pip's installed dependency snapshot minus a non-portable local `yolox @ file:///...` entry; it is not a full cross-platform lock with hashes.
- Install PyTorch CPU from `https://download.pytorch.org/whl/cpu`. Official PaddlePaddle CPU wheel source may need platform-specific selection. See `vision/README.md`.
- `vision/scripts/install_yolox.ps1` checks out YOLOX commit `6ddff4824372906469a7fae2dc3206c7aa4bbaee`, modifies upstream `requirements.txt` only, and verifies YOLOX-Nano checkpoint SHA-256. It has **not yet been tested from a fresh checkout/venv**.
- Run `python -m pip check`, `python -m pytest vision/tests -q`, and the separately invoked smoke scripts. Actual local database credentials must never be committed.

## License review (provisional, must verify at source)

- YOLOX source package identifies Apache-2.0; wheel build license information should be verified against upstream LICENSE.
- SQLAlchemy, Alembic, pgvector Python, wheel advertise MIT; Psycopg and its binary distribution advertise LGPL-3.0-only.
- PaddlePaddle, PaddleOCR, PaddleX, OpenCV, PyTorch, Sentence Transformers, transformer model and YOLOX *checkpoint* licenses/attribution and any separate pretrained weight terms require authoritative review before redistribution or production use. The project requires free/open-source tools; this report does **not** claim blanket license clearance.
- Model downloads are local. No paid cloud AI API was required for the tested smoke runs.

## Still pending under Issue #17

- Clean venv / clean repository checkout installation and script execution; ensure pinned dependencies actually resolve without existing caches.
- Fixture inventory, consent/provenance and full sharp/blurry/dark/repeated/distinct/text-free coverage check.
- License inventory finalized from authoritative licenses and model cards.
- Member 1 and Member 3 written approval of session/frame UUIDs, UTC timestamps, LiveKit room contracts, database embedding dimension 384, persistence/retention/API boundaries.
- Remaining acceptance review, authorized-file Git diff, pull request to `develop`, review and merge. LiveKit end-to-end room ingestion is dependent on teammate infrastructure and is not a claimed completed result.
'@
Write-Utf8NoBom 'docs\testing\m2-w1-vision-compatibility.md' $compat

Write-Host ''
Write-Host 'Documentation and model-default alignment complete. Run pytest and inspect git diff before committing.'
