# Sprint 1 physical live-stream verification — 2026-11-05

## Scope

This report records one controlled local acceptance run using a Samsung A53,
the self-hosted LiveKit container, the canonical FastAPI session lifecycle, the
private Python vision worker and the React dashboard. It does not claim that
OCR, object detection or embedding inference is implemented. A follow-up run
in this report does establish automatic quality selection and persistence.

## Environment

- Android device: Samsung A53 (`SM_A536E`), initially authorized over USB.
- LiveKit: `livekit/livekit-server:v1.13.11`, Docker container running with zero
  restarts and HTTP status 200 after the test.
- PostgreSQL: dedicated `visionassist_test` database through the ignored local
  `TEST_DATABASE_URL`.
- Session: one authenticated French session created through the canonical
  `/api/v1/sessions` endpoint with its private worker dispatched automatically.
- Credentials: short-lived scoped camera/viewer tokens only. Signing secrets and
  bearer tokens were not written to this report.

## Observed live path

1. The Android app joined as the expected camera identity and published its rear
   camera to the session room.
2. Backend status changed from `created` to `active`, with stream state
   `connected` and `camera_publishing=true`.
3. The Python worker's `last_received_at` advanced from
   `2026-11-05T02:11:55.378124Z` to `2026-11-05T02:11:58.426542Z` during a
   three-second sample. Queue depth reached and stayed bounded at 30.
4. The subscribe-only React viewer displayed the real phone video. Two browser
   observations three seconds apart had different screenshots and visibly
   different camera composition.
5. Camera publication, React playback and Python reception were therefore
   concurrent for the same backend session.

The first phone attempt was rejected with `invalid authorization token` because
USB text entry appended the fresh credential to stale masked field content. The
test returned through the app navigation so the controller was disposed, then
entered the fresh short-lived value in guarded chunks. The successful attempt
used the unmodified application connection path.

## Controlled storage verification

A temporary, unique, subscribe-only verification participant captured exactly
one live camera frame and passed it to the real `PostgreSQLFrameRepository` and
`ImageStore`:

- dimensions: 180 x 320;
- database session association: matched;
- initial processing status: `pending`;
- JPEG decoded dimensions: matched;
- JPEG size: 1,715 bytes;
- database and filesystem read-back: passed.

The run exposed an isolated-worker metadata bug: the frame repository loaded
`visual_frames` without first registering the `sessions` foreign-key target.
`vision/storage/repository.py` now loads the identity model inside its lazy ORM
boundary. A subprocess regression proves the table is present in a fresh
process; the focused repository suite passes 9 tests.

The test frame row and JPEG were deleted after read-back, and both deletion
checks passed. No captured test image remains from this verification.

## Teardown

The in-app viewer was already disconnected. The authenticated backend stop
endpoint was then called and polled; room deletion terminated the active
verification viewer. Repeating the stop remained idempotent. Independent checks
reported:

- API status: `stopped`;
- database status: `stopped` with `stop_requested_at` present;
- stream state: `disconnected`;
- camera publishing: false;
- LiveKit room participant count: 0.

Temporary backend and Vite listeners were stopped and ports 8000 and 5173 were
closed. The LiveKit container was intentionally left healthy for later work.

## Final regression evidence

- Backend and vision with PostgreSQL: 511 passed; one dependency deprecation
  warning, no failures or skips.
- Dashboard: strict type-check, lint and production build passed. The existing
  non-failing large-bundle advisory remains.
- Flutter: analyzer found no issues; 2 widget tests passed.

## Explicit remaining limitations

- The AI service remains unavailable because OCR, detection, embedding and
  retrieval are not yet implemented. This is separate from the now-verified
  deterministic frame-quality selection and persistence pipeline.
- Network-loss recovery, repeated camera Start/Stop, join-order variants and
  unauthorized-user live attempts were not manually fault-injected here;
  automated authorization/lifecycle regressions remain green.
- Peak model memory, full concurrent AI runtime capacity, artifact-specific
  weight licensing and owner sign-offs remain Sprint 1 acceptance work.

## Automatic selection and persistence follow-up

A second physical-device run exercised the implemented selector directly from
the LiveKit subscriber. The same Samsung A53 published changing rear-camera
video while the worker evaluated frames, rejected low-value candidates and
persisted selected frames without a manual capture participant.

Live evidence before shutdown showed:

- backend session `active`, stream `connected` and camera publishing true;
- worker state `processing` with `last_processed_at` advancing;
- 111 database rows at the observation point, each with a matching decodable
  JPEG and populated sharpness, novelty and information scores;
- observed frame sizes from 180 x 320 through 720 x 1280;
- the subscribe-only dashboard video playing at 720 x 1280 with media
  `readyState=4`; playback time advanced from 8.363 to 9.979 seconds during a
  1.5-second browser sample.

The authenticated stop completed while a few queued frames were still being
drained. The final database count was 124. Independent shutdown checks then
reported session/database `stopped`, stream `disconnected`, camera publishing
false, worker `stopped`, and both worker and room cleanup confirmations present.

Privacy cleanup removed exactly 124 rows and their 124 matching JPEGs, followed
by the isolated test session and user. The verification query confirmed zero
remaining rows for all three scopes. Temporary backend/dashboard listeners and
the credential state file were also removed; LiveKit itself was left running.

Implementation evidence also includes 54 focused selector/worker/configuration
tests, a real PostgreSQL/JPEG pipeline integration test, and the 511-test full
backend/vision PostgreSQL run above.
