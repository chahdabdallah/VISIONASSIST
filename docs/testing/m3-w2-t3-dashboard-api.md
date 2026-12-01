# Task 46: protected dashboard APIs

## Implemented backend routes

- GET /api/v1/questions?session_id=UUID&limit=20&cursor=CURSOR
- GET /api/v1/frames?session_id=UUID&limit=20&cursor=CURSOR
- GET /api/v1/frames/UUID
- GET /api/v1/frames/UUID/image

Bearer authentication and owning-session authorization are required.
Unknown and other-user resources return 404.
Frame metadata uses M2 PostgreSQLFrameRepository.
Images use M2 ImageStore.load, followed by JPEG encoding.
Private filesystem paths are never returned.
Successful metadata and image responses use private, no-store caching.
Question history preserves pending and failed states without invented answers.

## Pagination

Default limit: 20. Allowed range: 1 through 100.
Frames: captured_at DESC, frame_id DESC.
Questions: created_at DESC, id DESC.
Opaque cursors bind resource type, session and normalized filters.
Clients return next_cursor unchanged.
Cursor serialization requires joint M1/M2 agreement before acceptance.
Time filters require timezone-aware timestamps.

## M1 handoff

Fetch image_url with the Authorization bearer header and cache: no-store.
Convert the response blob using URL.createObjectURL.
Revoke object URLs when replaced or unmounted.
Never put bearer tokens in URLs or use unauthenticated image requests.
Handle missing/deleted images as unavailable; handle 401, 404 and 503.
Real dashboard consumption and synchronization remain joint checkpoints.

## M2 handoff

Use the same private VISION_IMAGE_STORAGE_DIR for worker and backend.
Do not expose this directory through a public static-file mount.

Still required from M2 and joint integration:
- Confirm retention excludes frames as deletion starts, including partial failures.
- Provide bounded image reading/decoding and agree image-size limits.
- Supply actual processed frames with OCR/detections.
- Agree cursor behavior and shared storage configuration.

Current ImageStore.load decodes before actual dimensions can be checked.
Backend declared-dimension and encoded-response limits do not establish
a strict decoder memory bound.
No independent historical expiry duration is invented.
Existing database rows and files are not proof that evidence is unexpired.
Concurrent deletion can race with a response already in progress.
M3 must connect the agreed retention interface when available.

## Verification

37 targeted tests passed, one dependency deprecation warning, 11.43 seconds.
Tests use PostgreSQL, M2 repository/storage and generated synthetic images.
They do not establish real camera, dashboard, OCR/YOLOX or retention acceptance.
Annotation-isolation and time-filter tests passed against M2's repository.
Full backend regression: 396 passed, one deprecation warning, 75.73 seconds.
After adding two tests, the frame endpoint suite passed 16 tests in 5.75 seconds. The expanded full suite has not been rerun.

PR target: develop. Reference issue #46.


## Real processed-frame handoff responsibilities

M2 owns producing and persisting actual selected frames, real OCR results,
object detections and private image files through its existing pipeline.
M2 provides consented or properly licensed sample media, frame/session UUIDs,
processing timestamps and the agreed retention/availability interface.
M3 does not implement or duplicate M2's processing pipeline.

M3 owns integrating those available interfaces and verifying that backend
metadata, image delivery and evidence references remain correctly authorized,
session-scoped and unavailable after deletion/expiry.

M1 owns displaying the returned metadata/images/history in its dashboard,
using authenticated image fetch and handling unavailable evidence.

Joint verification must record actual observed results. Synthetic fixtures
prove component behavior only; real processed-frame acceptance remains pending.
