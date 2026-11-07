# Member 2 / W1-T1 — Vision compatibility verification

**Scope:** Actual Windows CPU development machine, Python 3.11.9, Intel Core Ultra 7 155U, 16 GB RAM, no NVIDIA GPU. Model/runtime smoke tests were performed manually; unit tests were executed with pytest. This is **compatibility evidence**, not completed production services or statistical quality benchmarking.

## Verified components

| Component | Versions / identifiers | Evidence and result |
|---|---|---|
| Python / tests | 3.11.9; pytest 8.4.2; pytest-asyncio 0.26.0 | 51/51 unit tests pass; no live services required |
| NumPy / OpenCV | NumPy 2.4.6; opencv-contrib-python 4.10.0.84 | Image conversions and resizing passed; single OpenCV provider |
| PyTorch / torchvision | 2.9.1+cpu / 0.24.1+cpu | CPU tensor ops and compiled NMS passed; CUDA unavailable |
| Paddle runtime / OCR | paddlepaddle 3.2.0; paddleocr 3.2.0; paddlex 3.2.1 | Synthetic English `EMERGENCY EXIT` and French `ENTRÉE RÉSERVÉE` both recognized; PP-OCRv5 mobile detector and language-specific mobile recognizers |
| Object detection | YOLOX 0.3.0 source commit `6ddff4824372906469a7fae2dc3206c7aa4bbaee`; pretrained YOLOX-Nano checkpoint | Official `dog.jpg`: dog 85.5%, bicycle 80.3%, car 79.8%, annotated boxes visually checked; measured infer time 0.2188 s for one run |
| Sentence embeddings | sentence-transformers 6.2.0; transformers 5.21.0; model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | (3,384) embeddings; English–French similarity ~0.973 for matching door phrases; 3-text inference ~0.983 s after model loaded |
| LiveKit | livekit 1.1.21 | RTC imports and local 640x480 RGBA frame creation passed; NumPy/OpenCV conversions to RGB/BGR (480,640,3), 921600 RGB bytes |
| Database clients | psycopg/psycopg-binary 3.3.6; SQLAlchemy 2.1.6; pgvector Python 0.5.1; Alembic 1.20.1 | Python connections and 384-D pgvector binding verified |
| Database server | PostgreSQL 16; pgvector extension 0.8.7 | Dedicated `visionassist_test` DB on localhost:5433; cosine distances 0.0000, 0.0061, 1.0000 ordered correctly |
| Dependency resolution | customized inference-only YOLOX distribution; wheel 0.48.0 | `pip check`: no broken requirements; 51 tests passed in the final regression suite |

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
- Synthetic fixture inventory and loading checks covered English/French signs, objects, sharp/blurry/dark, repeated/different, and text-free scenes (51 automated tests passed).
- License inventory finalized from authoritative licenses and model cards.
- Member 1 and Member 3 written approval of session/frame UUIDs, UTC timestamps, LiveKit room contracts, database embedding dimension 384, persistence/retention/API boundaries.
- Remaining acceptance review, authorized-file Git diff, pull request to `develop`, review and merge. LiveKit end-to-end room ingestion is dependent on teammate infrastructure and is not a claimed completed result.

## Foundation patch verification

The foundation patch adds bounded-buffer shutdown/cancellation regression tests and a synthetic-fixture inventory. The user ran the expanded suite locally: 51 tests passed; pip check found no broken requirements. The checkpoint setting now defaults to the installer output location.

## Final handoff verification (2026-10-28)

- The user demonstrated `51 passed in 1.51s` and `pip check`: `No broken requirements found` after applying the foundation patch.
- `vision/scripts/verify_clean_install.ps1` creates a **separate** `.venv_issue17_check`, installs pinned dependencies and YOLOX, runs fast tests, and optionally real embeddings and LiveKit frame smoke tests. This procedure must be **executed successfully** before declaring clean-install reproducibility verified; creation of the script alone is not evidence of success.
- Prior English/French OCR, YOLOX-Nano inference, embeddings, and database connectivity were separately verified on the development machine. Fresh-environment verification does not replace the database service check already demonstrated.
- The hardware has 16 GB system RAM; **peak model process RAM was not captured**, and the observed embedding download+load time must not be represented as cached startup latency. Capture process peak and cached initialization if required by the reviewer.
- Team acceptance of shared LiveKit and API/database contracts must be acknowledged by Members 1 and 3; documentation does not imply approval.

## Clean Python 3.11 environment verification — 28 October 2026

Verified on Windows x64 in an independent Python 3.11.9 environment.

- Installed pinned CPU PyTorch and vision dependencies.
- Built and installed YOLOX 0.3.0 from pinned upstream commit.
- Verified YOLOX-Nano pretrained checkpoint SHA-256.
- Verified PyTorch, OpenCV, PaddlePaddle, YOLOX, LiveKit, psycopg, SQLAlchemy, Alembic and Sentence Transformers imports.
- Verified multilingual MiniLM embeddings: 384 dimensions.
- Embedding model load: 7.114 seconds.
- Embedding inference: 1.147 seconds.
- Verified LiveKit frame to OpenCV conversion.
- `pip check`: no broken requirements.
- `pytest vision/tests -q`: 51 passed in 1.31 seconds.

The reusable verification script encountered a PowerShell quoting issue during
its final import command. The remaining checks were executed separately in
the same clean environment and passed.

The real LiveKit streaming integration and shared application database
integration remain dependent on the approved cross-member contracts.

## Current follow-up status - 2026-11-05

The clean-environment results above supersede the earlier pending clean-install
notes. Upstream package and model license declarations are now recorded in
[sprint1-vision-license-inventory.md](sprint1-vision-license-inventory.md).
YOLOX weight-specific terms, actual artifact license archiving, peak model RAM
and cross-member approvals remain open. See the completion checklist for the
current live-integration status; earlier pending statements are historical.
