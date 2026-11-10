# VISIONASSIST — Vision Processing Foundation (Member 2)

This folder contains the **Sprint 1 vision foundation** plus implemented
LiveKit ingestion, quality/novelty frame selection and transactional selected-
frame persistence. OCR, object detection, embeddings and retrieval remain
separate services and must raise explicit not-ready errors rather than simulate
success.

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

The approved semantic-index model family is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, which produces **384-dimensional** vectors. Task 1 stores only embeddings generated with an explicitly configured immutable checkpoint revision. Set `VISION_EMBEDDING_ENABLED=true`, `VISION_EMBEDDING_MODEL_REVISION` and a local cached model path before enabling it; ordinary worker startup uses local files only and does not download model weights. See `docs/vision/semantic-retrieval.md` for schema, rebuild and limitation details.

OCR verification used PaddleOCR 3.2.0 with `PP-OCRv5_mobile_det` and `en_PP-OCRv5_mobile_rec` / `latin_PP-OCRv5_mobile_rec`; these are not yet wired into an implemented OCR service. YOLOX verification used **YOLOX-Nano**, not Tiny.

## Modules and responsibilities

- `config/settings.py`: environment parsing, validation and structured logging.
- `storage/models.py`, `interfaces.py`: internal frame, OCR, detection, storage and retrieval contracts.
- `ingestion/frame_buffer.py`: bounded async queue and drop-oldest behavior.
- `ingestion/livekit_subscriber.py`: future LiveKit track subscriber contract, not a connected production subscriber.
- `selection/frame_selector.py`: deterministic sharpness, entropy and scene-
  novelty selection with duplicate suppression scoped to each session.
- `storage/repository.py` and `storage/image_store.py`: transactional metadata
  and JPEG persistence with compensation on database failure.
- `enhancement/`, `ocr/`, `detection/`, `embeddings/` and `retrieval/`: independent
  service placeholders for later work.
- `worker.py`: bounded ingestion plus an asynchronous selection/persistence
  consumer with truthful evaluated/selected/persisted health counters.
- `tests/`: unit tests and separately invoked manual smoke scripts.

Details: `docs/vision/architecture.md` and `docs/testing/m2-w1-vision-compatibility.md`.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest vision\tests -q
.\.venv\Scripts\python.exe -m vision.tests.smoke_livekit
```

`smoke_database.py` prompts for an authorized PostgreSQL password; inspect its user, host, port and database before running. It was tested against localhost port 5433. Do not put credentials into tests or Git.

Performance timings and inference evidence are recorded in the compatibility
report; they are single-device demonstrations, not production service-level
guarantees. LiveKit room connection and actual Android camera frames were
verified on 2026-11-05. See the Sprint 1 live-stream verification report.

## Source control

Do not commit `.venv/`, actual `.env`, images or model binaries, downloaded YOLOX source, runtime caches or generated inference outputs. Coordinate shared schema changes with Members 1 and 3. Open a feature PR against `develop` after review; do not push to `develop` or `main` directly.

## Checkpoint default

The YOLOX installer saves `yolox_nano.pth` in `%LOCALAPPDATA%\VISIONASSIST`. `VisionSettings` uses the same default unless `VISION_YOLOX_CHECKPOINT` is explicitly configured.

## Accessibility objects beyond COCO

YOLOX-Nano uses the fixed COCO-80 vocabulary, which **does not include doors**.
For open-vocabulary accessibility labels such as `door`, `stairs`, `elevator`,
`exit sign`, `crosswalk`, and `curb`, install the local YOLO-World runtime:

```powershell
powershell -ExecutionPolicy Bypass -File vision\scripts\install_yolo_world.ps1
# The one-time text encoder is approximately 338 MB:
powershell -ExecutionPolicy Bypass -File vision\scripts\install_yolo_world.ps1 -IncludeTextEncoder
```

Then configure `VISION_DETECTION_BACKEND=hybrid` to retain YOLOX's fixed-class
detections while adding YOLO-World results, or `open_vocabulary` to use only
YOLO-World. The first command installs the 24.7 MB detector; the second also
installs the required approximately 338 MB CLIP text encoder. Set `VISION_OPEN_VOCABULARY_CLASSES` to a comma-separated prompt
list when the built-in accessibility vocabulary is not appropriate. The worker
does not download model weights during live inference. Open-vocabulary results
are evidence with confidence scores, not a guarantee of safe navigation.

## Synthetic test fixtures

The repository includes synthetic, non-personal fixture images in `test-data/vision/`; they are checked by `vision/tests/test_fixtures.py`. They do not benchmark accuracy; model accuracy is a later sprint task.

## One-command clean environment acceptance gate

From the repository root in Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File vision\scripts\verify_clean_install.ps1
```

This creates **`.venv_issue17_check` separately** from the working `.venv` and writes evidence outside Git to `%LOCALAPPDATA%\VISIONASSIST\issue17-evidence`. It downloads packages and may require significant disk space. Do not call the installation validated until the command prints `CLEAN INSTALL: PASSED`. The run checks pinned packages, YOLOX, imports, 51+ regression tests, actual embedding inference and a LiveKit frame smoke test. It is not a live-room integration test.

A written team agreement is still required for the cross-member contracts.
## Issue #18 — LiveKit ingestion

- `VisionWorker.start_session(session_id, token_provider=...)`: trusted backend-coordinated startup.
- `VisionWorker.stop_session(session_id)`: stop receiving, clear queue and close resources.
- `VisionWorker.get_health()`: internal diagnostic snapshot, not a public API.
- `LiveKitSubscriber` accepts only room `visionassist_<UUID>`, identity `vision_<UUID>`, publisher `camera_<UUID>` and camera video tracks. Tokens are supplied by Member 3, not generated here.
- Bounded frame queue defaults to 30. On loss of track, older queued frames are discarded.
- `python -m vision.scripts.livekit_ingestion_cli --mode synthetic --frames 40 --queue-size 3`: deterministic synthetic ingestion check (NOT real media).
- `python -m vision.scripts.livekit_ingestion_cli --mode live --session-id <UUID>`: smoke test with environment-provided authorized credentials. **Never copy tokens into documentation or logs.**
- See `docs/testing/m2-w1-t2-livekit-ingestion-report.md` for required real Android acceptance tests.
