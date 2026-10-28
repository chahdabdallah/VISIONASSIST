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
