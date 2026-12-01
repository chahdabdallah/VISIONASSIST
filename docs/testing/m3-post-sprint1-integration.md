# Backend integration follow-up — Tasks 44 and 45

## Implemented after merging develop

- Registered M2 multimedia ORM models in the shared metadata.
- Reused team pins: pgvector 0.5.1 and numpy 2.4.6.
- Joined multimedia/question migration histories at 60e3dd029055.
- Added question_evidence in ab6c052e1c47 after both parent schemas.
- Evidence links reference actual questions and visual_frames.frame_id.
- Duplicate question/frame links are rejected by a database constraint.
- Frame/question deletion cascades to evidence associations.
- Evidence recording requires an active worker lease, the question owner,
  the retrieval/generation stage, and completed frames in the same session.
- Polling returns only existing completed frames from the owned session.
- Session matching is enforced by the evidence service and read query;
  the individual foreign keys alone do not enforce same-session matching.
- M2 image existence/retention checks remain in its storage/retrieval layer.

## Real worker adapter

backend.app.services.vision_worker_adapter wraps M2's VisionWorker.
No vision source, frame-processing algorithm or second public API was added.

The adapter translates private start/status/stop commands to M2's lifecycle.
Credentials travel through stdin, never command-line arguments.
Stdout is reserved for correlated protocol replies.
Backend signing credentials are filtered from the child's environment.

Connection startup is asynchronous and bounded by a 20-second timeout.
Camera reception and visual inference remain distinct:
processed_frame_count stays zero and last_processed_at stays null because
this adapter does not perform visual inference.
Real frame buffering remains bounded by M2's configured queue.

Repeated starts deliver current credentials without another subscription.
The reconnect token provider uses the most recently supplied credential.
Expired credentials are rejected by the provider.
Changing the authorized LiveKit server during renewal is rejected.

## Automatic renewal

Workers are scheduled for renewal around half their remaining token life.
A five-second background loop processes up to four due sessions per batch.
It locks and rechecks the persisted session before issuing a scoped vision
credential. Missing, stopping, stopped, failed or stop-requested sessions
receive no new credentials.

This is a single coordinator-owning Windows backend deployment.
Timing is subject to database/transport waits and batch size.
No guarantee of uninterrupted real-network reconnection is claimed.
A terminally failed subscription is reported as error; credential delivery
alone does not prove it has recovered.
Previously issued LiveKit JWTs are not instantly revoked by stopping issuance.

## Worker installation

From repository root, in PowerShell:

uv venv --python 3.11 "$env:LOCALAPPDATA\VISIONASSIST\worker-venv"
uv pip install --python "$env:LOCALAPPDATA\VISIONASSIST\worker-venv\Scripts\python.exe" -r backend/requirements-worker.txt

This environment uses the backend's shared database dependency versions
and M2's pinned ingestion SDK packages. Do not install the complete vision
inference requirements over the backend environment.

## Runtime command for the joint test

From repository root, in PowerShell:

$workerPython = "$env:LOCALAPPDATA\VISIONASSIST\worker-venv\Scripts\python.exe"
$env:WORKER_COMMAND = ConvertTo-Json -Compress -InputObject @($workerPython, "-m", "backend.app.services.vision_worker_adapter")
$env:WORKER_CONTROL_TIMEOUT_SECONDS = "15"
$env:WORKER_CREDENTIAL_RENEWAL_ENABLED = "true"
& ".\.venv\Scripts\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

Keep database and LiveKit signing settings private in the approved environment.
Use M1's reachable LiveKit URL for the real test.
Configure the agreed bounded VISION_SAMPLING_FPS and VISION_MAX_QUEUE_SIZE.
Do not start the adapter directly in an interactive terminal: it expects
private JSON-line commands from the backend.

## Verification already observed

- Combined migrations passed empty-schema upgrade/check/downgrade/re-upgrade.
- Merged backend baseline: 327 tests passed.
- Evidence association integration: 13 tests passed against PostgreSQL.
- Adapter/transport/coordinator checks: 33 tests passed before scheduling.
- Renewal/worker application checks: 32 tests passed after wiring.
- Separate worker environment installed successfully; dependency check passed.
- Real M2 worker import and no-network lifecycle passed.
- Cross-environment private-pipe round trip passed with a fake subscriber.

The final combined regression and post-evidence migration round trip are
recorded separately after running them. Overlapping test counts are not added.

## Joint acceptance checklist — M1/M2 meeting

M1 operates its LiveKit server, Android camera publisher and dashboard viewer.
M2 verifies its real subscriber and owns frame processing/storage.
M3 verifies backend credentials, lifecycle/status, renewal and cleanup.

Together verify:
1. Backend-created UUID, room and participant identities agree.
2. Real camera, viewer and worker join with backend-issued scoped credentials.
3. Usable camera frames activate the session; readiness alone does not.
4. Camera loss/reconnect and worker loss produce truthful status.
5. Renewal reaches the existing worker without duplicate subscriptions.
6. Stop prevents new credentials/processing and confirms coordinated cleanup.
7. M1 actual phone WAV upload and matching retry work through the real API.
8. Visual deletion removes evidence links and prevents image delivery.
9. Run the bilingual AI feasibility demo on the chosen demonstration laptop.

These real-network, phone and demo-machine checkpoints have not been
established by the component tests above. They remain joint acceptance gates.
PR review and merge into develop are also required before marking Done.


## Final regression result

- Full backend suite: 359 passed, one deprecation warning, 65.38 seconds.
- Post-evidence empty-schema upgrade/check/downgrade/re-upgrade/check passed.
- Temporary verification schema removed.
- git diff --check reported no whitespace errors.
- Real-network and phone checkpoints remain pending joint verification.
