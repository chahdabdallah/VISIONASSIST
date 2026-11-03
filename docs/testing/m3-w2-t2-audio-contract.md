> Integration update: see m3-post-sprint1-integration.md for the implemented evidence association, real-worker adapter and credential renewal. Earlier pending statements below describe the original checkpoint; joint acceptance remains pending.

# M3-W2-T2 — Audio question ingestion

## Scope and verified behavior

The backend accepts authenticated audio submissions through:
POST /api/v1/questions/audio

Required multipart fields:
- session_id: full UUID
- client_request_id: full UUID
- language: en or fr
- audio: WAV file

New submissions require an owned active session without a stop marker.
Successful submission returns HTTP 202 with question_id, session_id,
status, language and created_at.

Matching retries are scoped to user/session/client_request_id and return
the existing job. Reusing that ID with different normalized audio or
language returns 409. An existing matching job may be retrieved by retry
after the session becomes inactive; a new question cannot be created.

## Audio format and limits

Implemented baseline:
- RIFF WAV, uncompressed PCM.
- Mono, signed 16-bit samples, 16000 Hz.
- Duration: 0.25 through 30 seconds.
- Maximum audio file: 1048576 bytes.
- Maximum multipart body: configured audio limit plus 16384 bytes.
- Exactly four named parts; duplicate and unexpected fields are rejected.
- Accepted MIME types: audio/wav, audio/x-wav, audio/wave, audio/vnd.wave.
- Upload reading timeout: 15 seconds by default.

Content is checked independently of the filename and declared MIME.
Recorder metadata is removed before storage and normalized hashing.
Silence rejection uses RMS; it does not establish speech detection or
rejection of every background-noise condition.

Rate defaults: six new questions per user per minute and three unfinished
questions per user. Owner-row locking serializes submission decisions.
Matching retries do not create another file or consume another job slot.
These limits do not replace deployment-level connection/request limits.

## Private storage and retention

Audio is stored outside the repository:
LOCALAPPDATA/VISIONASSIST/private-audio

Only internally generated UUID-based WAV keys are accepted.
User filenames are never used as storage paths.
Private keys and input hashes are omitted from public responses.
Windows directory access inherits the user-profile ACL; cross-account
access restrictions have not been separately verified.

Input retention defaults to 900 seconds, configurable from 60 to 3600.
Terminal-job inputs and expired media are deleted by periodic maintenance.
Missing files are treated as already deleted. Failed deletion is retryable.
Orphan scans delete recognized, unreferenced WAV files older than 3960 seconds.
Unknown filenames and symlinks are not swept.

Maintenance runs every five seconds in bounded batches. A complete scan
can take multiple batches; retention is not an exact deletion deadline.
Database lock and statement waits are bounded. No strict end-to-end
shutdown deadline is claimed for every filesystem/network failure.

## Persisted lifecycle and restart handling

States:
queued, transcribing, retrieving, generating, synthesizing,
completed, failed, canceled.

Questions persist identity, audio metadata, deadlines, attempts, worker
lease and safe error fields in PostgreSQL.

The internal claim/advance/renew services enforce lease ownership,
expiration and ordered transitions. Retrieval requires a transcript;
completion requires a persisted nonempty answer.

Maintenance reconciles expired processing leases as failed and cancels
unfinished questions when the session is no longer active.
Fresh queued jobs remain queued until a real processing component claims
them, or fail when their deadline expires. Default deadline is at most
300 seconds and never exceeds configured input retention.

No STT/VLM/TTS engine is invoked by this task. Synthetic answer fixtures
exercise delivery tests only. Queued jobs expose no fabricated transcript,
answer or evidence.

## Status and answer audio

GET /api/v1/questions/{question_id}
requires authenticated ownership and returns the contract status shape.

GET /api/v1/questions/{question_id}/audio:
- 202 with Retry-After while processing.
- 409 for failed/canceled jobs.
- 404 for unknown, inaccessible, expired, deleted or missing audio.
- 503 for invalid stored audio or unsupported declared output MIME.
- 200 audio/wav for a verified stored PCM mono 16-bit WAV.

Audio responses use private, no-store and nosniff headers.
Status advertises audio_url from current answer metadata; delivery
independently checks the actual file and may return 404/503.

## Database and evidence coordination

Migration ce88dbb2d698 follows 340111087e02 in the shared Alembic history.
It creates questions and answers, the scoped idempotency constraint and
the composite session-owner foreign key.

The question_evidence table and visual_frames foreign key are NOT
implemented yet. Coordinate M2's actual visual_frames table, migration
revision, association fields and deletion policy before adding that
migration. No substitute visual table is introduced.
evidence_frame_ids currently remains empty.

## Verification recorded

- Complete backend suite: 319 passed, one deprecation warning, 53.62 seconds.
- After five additional API rejection tests:
  test_question_upload_api.py: 21 passed, one warning, 7.10 seconds.
- Final combined suite: 326 passed, one deprecation warning, 56.34 seconds.
- git diff --check reported no errors.

Tests use the dedicated PostgreSQL test database and temporary synthetic
media. Ordinary endpoint tests disable periodic maintenance; dedicated
maintenance tests verify its batch behavior and runner lifecycle.
Lease recovery tests include a database reload, not a full operating-system
crash test. Three simultaneous service submissions using separate PostgreSQL connections produced one job and one file. Three competing worker claims produced one accepted lease. These are service-level concurrency tests, not HTTP load testing.

The warning concerns Starlette's deprecated AnyIO BlockingPortal alias.

## Reproduction

Use Python 3.11 and install backend/requirements.txt.
Start PostgreSQL in WSL and keep that terminal open.
Apply the shared Alembic history to the dedicated test database.
Set TEST_DATABASE_URL privately to that database, then run:

python -m pytest backend/tests -q -x --tb=short

Do not run database tests against production data.
Do not paste database credentials into reports.

Start the public application from repository root:

python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

Use existing authenticated session APIs. An active session requires the
real configured camera/worker integration; do not forge production state.

## M1 handoff and real-phone checkpoint

M1 must confirm the actual phone recorder produces the implemented WAV
format or explicitly agree conversion before upload.

Upload actual consented phone audio using the four multipart fields,
Authorization: Bearer, and a stable UUID client_request_id for retries.
Poll the returned question_id. Use the protected audio endpoint with
authentication when audio_url becomes available.

Still record:
- Phone/device and recorder configuration.
- Actual MIME, channels, sample width, sample rate and duration.
- Upload response and duplicate retry outcome.
- Polling and eventual real answer playback after engine integration.

No actual phone upload through this endpoint has been demonstrated yet.

## Remaining acceptance gates

- Real M1 phone upload and format agreement.
- Coordinated question_evidence/visual_frames migration.
- HTTP load testing and full process-restart checkpoints.
- Later real processing-engine integration through persisted jobs.
- Reviewed PR linked to issue #45 and merged into develop.

This report does not claim full task acceptance or real M1/M2 integration.


## Additional verification

- Upload API suite after additional rejection checks: 21 passed.
- PostgreSQL concurrency suite: 2 passed.
- Shared migration chain verified in an empty temporary schema inside the
  dedicated test database: upgrade head, check, downgrade base, upgrade head,
  check all passed. Temporary schema removed afterward.
- Reproduce migration verification from repository root:
  python -m backend.scripts.check_question_migrations

The migration script uses visionassist_migration_test and never drops the
database or its existing application tables. It creates and removes only
its own randomly named verification schema.

The evidence association schema remains deferred until the M2 migration
and deletion semantics are coordinated. This is an outstanding deliverable,
not an implemented feature.


## Coordinated follow-up ? M1 and M2

### M1: phone recording and playback

Member 3 supplies the implemented authenticated upload, polling and
answer-audio endpoints. M1 supplies the actual phone recording client.

Confirm or convert the recording to WAV PCM signed 16-bit, mono, 16000 Hz.
Send session_id, language, client_request_id and audio as multipart fields.
Keep the same client_request_id for retries of the same submission.
Use backend-issued authentication and an actual owned active session.

Joint checkpoint:
1. Record consented English and French samples on the actual phone.
2. Record actual format, MIME, duration, byte count and device details.
3. Upload through the real endpoint and record its 202 response.
4. Retry the same submission and verify the same question_id.
5. Poll state and verify no invented transcript or answer.
6. After the later real processing integration, verify authenticated WAV
   playback, expired/deleted audio rejection and session-stop behavior.

Do not represent queued jobs as already answered. No mobile code is
implemented or duplicated by this backend task.

### M2: evidence schema coordination

M2 owns visual_frames and its storage/deletion implementation.
M3 owns questions, answers and the future question_evidence association.

Before M3 writes the evidence migration, agree:
- Exact visual_frames table name and UUID primary key.
- The committed migration revision that creates it.
- Approved association columns and constraints from DATABASE_CONTRACT.md.
- Required ordering/merge dependencies in the single Alembic history.
- Evidence deletion, retention and stale/deleted-frame response behavior.

M3 then implements the question_evidence model and migration against that
actual schema and adds database/API tests. Do not introduce a placeholder
visual_frames table or an alternative migration history.

Until this coordination is complete, evidence_frame_ids remains empty.
This association remains an unfinished coordinated deliverable.

### Ownership and completion

M1/M2 checkpoints are deferred for coordinated integration, not claimed
as passed. Member 3 still participates in integration, implements its
evidence association, and records actual results.

Independent implementation can be committed and reviewed with these gates
explicitly disclosed. Issue #45 must not be marked fully Done until its
required acceptance checks and reviewed merge into develop are complete.


## Separate-process recovery verification

One additional test passed in 3.69 seconds:
test_fresh_process_reconciles_abrupt_worker_exit.

A worker process committed a one-second lease and exited using os._exit.
After expiration, a separate process reconciled the persisted job as failed
with PROCESSING_INTERRUPTED, cleared the lease and fabricated no transcript.
This verifies interrupted worker recovery, not a complete backend/OS reboot.

The combined suite previously passed 326 tests; this additional test passed
separately afterward.
