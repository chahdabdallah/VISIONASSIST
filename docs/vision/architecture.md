# VISIONASSIST — Vision Subsystem Architecture

**Project:** VISIONASSIST  
**Owner:** Member 2 — Vision Processing and Multimedia Database  
**Stage:** Sprint 1 — Integrated Foundation  
**Tasks:** #17, #18, #19  
**Status:** Sprint 1 implementation integrated; end-to-end streaming verification pending.

---

## 1. Overview

The vision subsystem is responsible for receiving camera frames from LiveKit, preparing them for image processing, and managing visual observations in the shared multimedia database.

Member 2 owns the Python vision worker, frame ingestion, frame-selection interfaces, OCR, object detection, embeddings, multimedia persistence and retrieval implementation.

The subsystem is designed to work with:

- **Member 1:** Flutter Android camera publisher, self-hosted LiveKit server and React dashboard.
- **Member 3:** FastAPI backend, authentication, session management, LiveKit credentials, shared database infrastructure and AI orchestration.

Sprint 1 established the vision architecture, implemented the LiveKit frame-ingestion foundation, and added multimedia database persistence.

The complete automatic frame-selection, OCR, object-detection and semantic-retrieval pipeline is not yet implemented.

## 2. Sprint 1 Implementation Status

### Task #17 — Vision Environment and Architecture

Implemented:

- Python 3.11 development environment and dependency configuration.
- Modular Python package structure.
- Shared vision interfaces and data models.
- Configuration and validation.
- Bounded frame-buffer implementation.
- Vision-worker architecture and lifecycle foundation.
- Synthetic test fixtures.
- Individual model/runtime compatibility checks.
- Initial documentation and tests.

The following technologies were tested independently:

- OpenCV and NumPy.
- PaddleOCR with PP-OCRv5 mobile detection and English/Latin recognition models.
- YOLOX-Nano with CPU-based inference.
- Sentence Transformers with multilingual MiniLM embeddings.
- LiveKit Python SDK.
- PostgreSQL, SQLAlchemy, Alembic and pgvector.

These individual tests demonstrate model and dependency feasibility, not an integrated image-processing pipeline.

### Task #18 — LiveKit Frame Ingestion

Implemented:

- Python LiveKit subscriber.
- Connection to authorized LiveKit rooms using externally supplied credentials.
- Subscription handling for camera video tracks.
- Video-frame reception and conversion to OpenCV-compatible BGR NumPy arrays.
- Session and track identity handling.
- Bounded asynchronous frame buffering.
- Frame-rate sampling and overload handling.
- Connection lifecycle management.
- Disconnection, retry and recovery handling.
- Worker startup and shutdown operations.
- Synthetic ingestion tests and regression tests.

The source is primarily located in:

- `vision/ingestion/livekit_subscriber.py`
- `vision/ingestion/frame_buffer.py`
- `vision/worker.py`
- `vision/scripts/livekit_ingestion_cli.py`

**Verification boundary:** Automated and synthetic ingestion tests have passed. The Python vision worker has not yet been demonstrated receiving real Android camera frames simultaneously with the React dashboard in the final integrated system.

### Task #19 — Multimedia Database and Persistence

Implemented:

- PostgreSQL multimedia schema integrated into the shared database.
- SQLAlchemy multimedia ORM models.
- One coordinated Alembic migration history.
- Selected-frame data models.
- Protected JPEG filesystem storage.
- Frame metadata persistence and retrieval.
- OCR and detected-object record persistence.
- Session-scoped queries.
- Failure handling, transaction rollback and file-preservation safeguards.
- Idempotency and duplicate-record handling.
- Orphan-image reconciliation support.
- Database integration and regression tests.

The implementation is primarily located in:

- `vision/storage/models.py`
- `vision/storage/orm_models.py`
- `vision/storage/image_store.py`
- `vision/storage/repository.py`
- `vision/storage/reconciliation.py`
- `database/migrations/versions/b19f0a7c41e2_multimedia_schema.py`

The shared database and multimedia repository have been tested independently of a complete live-camera processing pipeline.

## 3. System Architecture

The complete intended architecture is:

```text
Member 1 — Flutter Android Application
               |
               | Rear-camera WebRTC publication
               v
Member 1 — Self-Hosted LiveKit Server
               |
               | Authorized video subscription
               v
Member 2 — Python LiveKit Subscriber
               |
               | Camera frame decoding
               v
        OpenCV BGR NumPy Image
               |
               v
         FrameCandidate
               |
               v
        Bounded FrameBuffer
               |
               v
       Frame Selection
       [Future integration]
               |
               v
      SelectedFrame
               |
       +-------+-------+
       |               |
       v               v
   PaddleOCR       YOLOX-Nano
   [Pending]        [Pending]
       |               |
       +-------+-------+
               |
               v
       Text / Object Metadata
               |
               v
       Semantic Embeddings
       [Pending integration]
               |
               v
       Multimedia Repository
       [Persistence implemented]
               |
       +-------+-------+
       |               |
       v               v
   PostgreSQL     Protected JPEG
   + pgvector       Storage
       |
       v
Member 3 — FastAPI / AI Integration
               |
               v
Member 1 — React Dashboard
```

### Important Implementation Distinction

The diagram represents the planned complete data flow.

The following components are already implemented as separate foundations:

- LiveKit frame ingestion.
- Bounded frame buffering.
- Worker lifecycle management.
- Multimedia database schema.
- Frame repository.
- Protected JPEG storage.

The automatic processing path connecting selected frames to OCR, object detection, embeddings and persistence remains future integration work.

The individual AI models have been tested for feasibility, but their service implementations must not be presented as operational production components.

## 4. Vision Data Models

Shared vision data models are defined in `vision/storage/models.py`.

### FrameCandidate

Represents a camera frame received from LiveKit.

It carries information such as:

- Session identifier.
- Frame reception timestamp.
- Image data.
- Frame width and height.
- Source participant information.
- LiveKit track identity.

The image is represented as a NumPy array suitable for OpenCV processing.

A `FrameCandidate` is not automatically a frame selected for permanent storage.

### SelectedFrame

Represents a frame chosen for multimedia persistence.

Its information includes:

- Unique frame identifier.
- Session identifier.
- Capture timestamp or documented fallback.
- Image pixels.
- Optional quality-related metadata.

The final selection algorithm is planned for a later sprint.

### OCRResult

Represents recognized text associated with a frame.

Its structure supports:

- Recognized text.
- Normalized text where applicable.
- Confidence information.
- Text-region coordinates.
- Language information where available.

The OCR service interface exists, but the complete application OCR-processing service is not yet implemented.

### DetectionResult

Represents an object-detection observation.

It supports:

- Detected object label.
- Confidence.
- Bounding-box coordinates.
- Model identifier.

The planned detector is YOLOX-Nano. The full detector service remains pending integration.

### FrameRecord

Represents persisted multimedia frame metadata.

It associates:

- Frame ID.
- Session ID.
- Timestamp.
- Stored image reference.
- Image dimensions.
- Processing status.

The repository separates multimedia metadata in PostgreSQL from image bytes stored in protected filesystem storage.

## 5. Frame Ingestion and Buffering

The Python vision subscriber uses the LiveKit Python SDK to receive video frames from authorized rooms.

The expected flow is:

1. Member 3 supplies an authorized session and scoped worker credentials.
2. The vision worker joins the corresponding LiveKit room.
3. The subscriber identifies the camera video track.
4. LiveKit video frames are received.
5. Frames are converted to OpenCV-compatible BGR NumPy arrays.
6. Frame candidates retain the relevant session and track metadata.
7. The bounded frame buffer receives candidates.
8. Downstream processing components can consume available frames.

### Bounded Buffer

The `FrameBuffer` has a configurable maximum capacity.

When incoming frames exceed the available capacity, older queued frames can be discarded instead of allowing the queue to grow without limit.

This approach is important because video frames may arrive faster than computationally expensive OCR and object-detection models can process them.

The buffer helps limit queued-frame memory growth, but it does not establish a complete application-wide memory bound.

### Frame Sampling

Sampling limits the number of frames considered for processing.

The intended benefit is to avoid processing every frame of a high-frame-rate camera stream.

The implementation includes sampling behavior, but final sampling parameters must be evaluated against real streaming hardware and the later image-processing pipeline.

## 6. Vision Worker Lifecycle

The worker lifecycle is managed in `vision/worker.py`.

Its responsibilities include:

- Starting the worker.
- Managing session-specific ingestion.
- Interacting with the LiveKit subscriber.
- Handling stopping and shutdown.
- Releasing session-specific resources.
- Clearing temporary buffered frames.
- Avoiding overlapping or duplicate operations where supported.

A worker's lifecycle state does not automatically prove that OCR, object detection or database persistence is running.

The current implementation and its synthetic tests provide the foundation for later fully coordinated backend-driven processing.

### Disconnection and Recovery

The LiveKit ingestion implementation includes handling for connection failures and recovery scenarios.

Automated tests cover selected retry, disconnect and cleanup behavior.

Real Android-to-Python reconnection behavior remains an integration acceptance requirement.

## 7. Multimedia Database Architecture

VISIONASSIST uses one shared PostgreSQL database coordinated by Member 3.

Member 2 contributes multimedia models, repository operations and approved visual-data migrations.

The multimedia schema includes:

1. `visual_frames`
2. `frame_ocr`
3. `frame_objects`
4. `vision_processing_events`

These tables integrate with the shared user and session structures.

### Alembic Migration History

The shared migration history is:

```text
ad2dffcc02df
      |
      v
86de4c3f924b
      |
      v
b19f0a7c41e2
```

The final Sprint 1 multimedia migration is:

`b19f0a7c41e2_multimedia_schema.py`

The project must maintain one coordinated Alembic history without conflicting heads.

### PostgreSQL and pgvector

PostgreSQL stores the structured multimedia records.

pgvector provides database support for vector representations used in future semantic retrieval.

The tested multilingual MiniLM model produces 384-dimensional embeddings.

The selected embedding model and final vector-dimension contract must be approved before depending on that dimension across future services.

### Protected Image Storage

Selected image bytes are stored separately from structured PostgreSQL metadata.

The filesystem storage implementation uses UUID-based image identifiers.

Private image files should remain outside publicly accessible web directories.

The FastAPI backend will be responsible for authenticated access to protected media.

## 8. Repository and Failure Handling

The multimedia repository is implemented in:

`vision/storage/repository.py`

It provides operations for persisting and retrieving multimedia observations using the shared database infrastructure.

### Data Integrity

The implementation includes safeguards for:

- Duplicate frame identifiers.
- Metadata inconsistencies.
- Database transaction failures.
- Newly created image cleanup following failed database operations.
- Preservation of previously committed images.
- Ambiguous database commit outcomes.
- Session-scoped multimedia access.

### Filesystem and Database Consistency

PostgreSQL transactions do not automatically include filesystem operations.

Therefore, storing a JPEG and inserting its database record are separate operations that need coordinated failure handling.

The repository contains safeguards and regression tests for these scenarios.

Orphan-image reconciliation is supported, but automatic deletion requires additional coordination and safety review.

## 9. Configuration

Configuration is handled through `vision/config/settings.py`.

The `VisionSettings` configuration supports environment-based settings for the vision subsystem, including:

- Database connection.
- LiveKit connection.
- Worker identity.
- Frame-buffer capacity.
- Sampling behavior.
- OCR language choices.
- Detection-related settings.
- Logging.
- Processing-device selection.

The `vision/.env.example` file documents configuration options.

It is a template and should not be assumed to load automatically.

### Security Rules

- Never commit real database passwords.
- Never commit LiveKit signing secrets.
- Never hardcode publisher or subscriber tokens.
- Never expose private image paths to unauthorized clients.
- Do not create a second independently maintained public FastAPI backend.
- Member 3 owns external authentication and authorization.
- Member 1 owns camera publication and LiveKit server configuration.
- Member 2 must consume appropriately scoped worker credentials.

## 10. Cross-Member Integration Contracts

The authoritative shared contracts are:

- `docs/contracts/API_CONTRACT.md`
- `docs/contracts/DATABASE_CONTRACT.md`
- `docs/contracts/STREAMING_CONTRACT.md`

### Member 1 Responsibilities

- Flutter camera publication.
- LiveKit server configuration.
- React dashboard.
- Mobile accessibility.
- Frontend streaming lifecycle.

### Member 2 Responsibilities

- Python LiveKit subscription.
- Frame conversion and buffering.
- Frame selection and image-processing services.
- Multimedia persistence.
- Visual retrieval.

### Member 3 Responsibilities

- FastAPI backend.
- Authentication and authorization.
- Session ownership.
- LiveKit token issuance.
- Shared database infrastructure.
- AI voice and vision-language orchestration.

### Shared Session Convention

The streaming contract defines:

```text
Room:
visionassist_<full_session_uuid>

Camera participant:
camera_<full_session_uuid>

Vision worker:
vision_<full_session_uuid>
```

The backend-generated session UUID is the common identity used across the system.

Member 2 must not invent an unrelated session ID for the same camera session.

Real end-to-end validation using these conventions remains pending.

## 11. Testing and Verification

### Sprint 1 Automated Tests

The combined integration branch was tested with:

```powershell
.\.venv\Scripts\python.exe -m pytest vision\tests backend\tests -q
```

Latest recorded result:

```text
136 passed
15 skipped
1 dependency deprecation warning
```

The skipped tests must not be treated as passed.

A previous PostgreSQL-enabled integration run recorded 151 passing tests.

### Database Verification

Previous testing verified:

- PostgreSQL database connectivity.
- Shared Alembic migration history.
- Multimedia insert/retrieve behavior.
- OCR and object metadata persistence.
- JPEG storage.
- Failure-recovery safeguards.
- Session-scoped access.
- Selected concurrent-write scenarios.

Detailed evidence is recorded in:

`docs/testing/m2-w1-t3-multimedia-database-report.md`

### Vision Compatibility Verification

Individual model tests verified:

- PaddleOCR English and French sample recognition.
- YOLOX-Nano object detection on test imagery.
- Multilingual text embeddings.
- LiveKit frame-format conversion.
- PostgreSQL/pgvector compatibility.

Detailed results are recorded in:

`docs/testing/m2-w1-vision-compatibility.md`

These results do not establish production detection accuracy, complete pipeline throughput or end-to-end user latency.

## 12. Known Limitations and Pending Work

### Remaining Cross-Member Integration

- Real Android-camera-to-Python vision-worker subscription has not been demonstrated in the combined system.
- Simultaneous React dashboard and Python-worker subscription remains unverified.
- Backend-coordinated worker startup and termination require integration.
- Full session lifecycle and credential delivery require coordinated implementation.
- Formal approval of the shared API, streaming and database contracts remains pending.

### Future Vision Processing

- Automatic frame-quality scoring and selection.
- Image enhancement.
- Integrated PaddleOCR processing.
- Integrated YOLOX-Nano detection.
- Embedding generation for stored observations.
- Semantic and historical retrieval.
- Complete evidence-grounded AI integration.

These are planned development tasks, not completed Sprint 1 features.

### Resource and Performance Limitations

- Development tests were performed primarily on Windows CPU hardware.
- Peak combined model memory was not measured.
- Full simultaneous operation with the backend, vision worker and local AI models remains unverified.
- Real end-to-end response latency has not been established.
- Model checkpoint licenses and redistribution conditions require final review.

### Known Library Compatibility Observations

Earlier local tests found:

- A native LiveKit RGBA-to-RGB24 conversion path failed; explicit NumPy/OpenCV conversion succeeded.
- Importing PaddlePaddle before PyTorch caused a Windows native-library loading error in one tested environment.
- Importing PyTorch first worked in that environment.

These observations should be re-evaluated if the dependencies, model-loading sequence or execution environment change.

Process isolation may be considered if native-library conflicts reappear.

### Database Environment

PostgreSQL 16 and pgvector were tested using an isolated database configuration, including local port 5433.

That test port must not be assumed to be the deployment database port.

## 13. Sprint 2 Handoff

Sprint 1 provides the foundations required for further image-processing and cross-member integration.

The next development work should build on the existing modules instead of replacing them.

Key priorities include:

- Connecting the authorized camera stream to the Python worker.
- Running frame selection on real incoming images.
- Integrating PaddleOCR and object detection.
- Persisting selected frames and generated observations.
- Connecting the backend session lifecycle to the vision worker.
- Maintaining consistent session, frame and evidence identifiers.
- Measuring processing latency and resource consumption.

All new implementations must preserve the approved shared contracts and existing regression tests.

## 14. Conclusion

Member 2's Sprint 1 work established the Python vision architecture, implemented the LiveKit frame-ingestion foundation, and integrated multimedia persistence into the shared PostgreSQL database.

The source is integrated with the Member 1 and Member 3 contributions in the Sprint 1 integration branch.

The existing automated tests provide evidence that the implemented foundations remain functional.

The complete live-camera-to-AI processing workflow is not yet implemented or verified.

This document records the actual Sprint 1 implementation boundaries and provides the architectural foundation for Sprint 2.