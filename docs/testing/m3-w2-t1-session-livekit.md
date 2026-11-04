> Integration update: see m3-post-sprint1-integration.md for the implemented evidence association, real-worker adapter and credential renewal. Earlier pending statements below describe the original checkpoint; joint acceptance remains pending.

# M3-W2-T1 — Session APIs, LiveKit and Worker Coordination

Status: Backend implementation checkpoint; real integration pending.
Verification date: 2026-10-28.
Platform: Windows, Python 3.11.15, PostgreSQL 16.
PR target: develop. Issue: #44.

## Implemented

- Authenticated POST /api/v1/sessions.
- Owner-protected POST /api/v1/sessions/{id}/viewer-token.
- Owner-protected POST /api/v1/sessions/{id}/stop.
- Owner-protected GET /api/v1/sessions/{id}/status.
- Full UUID room and camera/worker identity conventions.
- Unique dashboard identities and scoped server-signed JWTs.
- Default token TTL: 300 seconds; allowed configuration: 60–900 seconds.
- Language and stop-request timestamp persisted.
- UTC stop response normalization.
- Separate camera, worker and AI health.
- Private JSON-lines subprocess transport with timeouts.
- Windows single-controller deployment with per-session OS locks.
- Repeated/concurrent startup protection and child crash handling.
- Database ownership/state checks before worker dispatch.
- Stop intent persisted before external cleanup.
- Separate durable worker/room cleanup checkpoints.
- Internal camera/viewer renewal guard; no new publisher-renewal route.
- Structured failure logging without command/token contents.

## Migrations

Single shared Alembic chain:

- 86de4c3f924b: users/sessions foundation.
- be659f4ff35b: language and stop-request timestamp/check constraint.
- 340111087e02: worker and room cleanup checkpoint timestamps.

Both development and dedicated test databases were upgraded.
Development Alembic check reported no new upgrade operations.

## Runtime configuration

Private environment variables:

- LIVEKIT_URL: actual server WebSocket URL.
- LIVEKIT_API_KEY / LIVEKIT_API_SECRET: backend-only signing credentials.
- LIVEKIT_TOKEN_TTL_SECONDS: default 300.
- WORKER_COMMAND: JSON argument list for an approved pipe adapter.
- WORKER_CONTROL_TIMEOUT_SECONDS: default 5.
- CAMERA_FRAME_FRESHNESS_SECONDS: default 3.

WORKER_COMMAND is intentionally unset until the M2 adapter is agreed.
The proposed launch command must be supplied by the adapter owner; the
existing python -m vision.worker skeleton is not a compatible pipe adapter.

Run the configured backend as one process:

    python -m uvicorn backend.app.main:app

Multiple coordinator-owning backend processes are not supported by this
deployment. A controller lock rejects competing ownership.

## Private worker protocol proposal

Source: backend/app/services/worker_protocol.py.

- Input/output: UTF-8 JSON lines over private stdin/stdout.
- start carries request/session UUID, room, identity, URL, scoped token, expiry.
- status/stop carry request/session UUID.
- Replies must match both UUIDs.
- stdout is reserved for protocol replies.
- Signing secrets are removed from inherited environment variables.
- The trusted adapter must not reload backend signing secrets from files.
- Tokens must never be logged or placed in command-line arguments.
- A stop acknowledgment confirms cleanup only when state=stopped and
  cleanup_complete=true.
- The adapter must clean up and exit when its parent pipe closes.
- Worker health is not inferred from process existence alone.

M2 must confirm the adapter and report actual decoded camera frames using
camera_frame_received, camera_publisher_identity and last_received_at.
These fields are proposals, not evidence of implemented M2 integration.

## Activation and cleanup

Activation requires an owned created session, a verified unmuted camera
publication, and a fresh worker-reported frame from camera_<session_uuid>.
Stopping/stopped/failed sessions cannot be reactivated by late observations.
AI health stays unavailable until independently verified.

Initial stop response acknowledges stopping. Status reports eventual stopped.
Finalization requires both persisted cleanup confirmations.
Repeated stop retries incomplete cleanup and reuses recorded checkpoints.
Automatic retries are wired into application startup/shutdown. They start when enabled and at least one cleanup adapter is configured. The scheduler polls every 5 seconds by default and selects at most 4 sessions per pass, rotating through pending sessions.

A crash between an external acknowledgment and its database commit can
still require reconciliation. Unknown cleanup is never marked successful.

LiveKit room deletion disconnects current participants. Self-hosted LiveKit
does not revoke already-issued JWTs. New backend credentials are denied after
stop; old-token replay during remaining TTL is an integration/security gate.
Never claim immediate token revocation from room deletion alone.

## Verification evidence

- Earlier complete backend suite: 123 passed, one dependency warning.
- Camera observation unit suite: 14 passed.
- Latest credential/API subset: 60 passed.
- Full suite after the latest changes: 167 passed, one dependency warning, in 27.59 seconds.

Tests include real PostgreSQL, actual subprocess fakes, and mocked LiveKit
server responses. These categories must not be presented as real streaming.

The dependency warning concerns Starlette's deprecated AnyIO portal alias.

## Real-room acceptance procedure

1. M1 supplies an approved self-hosted server and Flutter/React clients.
2. M2 supplies the agreed adapter and actual subscriber implementation.
3. Configure secrets privately and the approved adapter command.
4. Log in and create an owned session.
5. Verify camera, dashboard and worker use the same room/session UUID.
6. Publish actual phone video and verify real frame receipt.
7. Check that status separates camera, worker and AI availability.
8. Test wrong-user access, expired/invalid/wrong-room tokens on the server.
9. Repeat startup/stop; confirm no duplicate subscriber.
10. Verify actual worker/buffer cleanup and room disconnection.
11. Test delayed reconnect and old-token replay without renewed processing.
12. Test failure/restart recovery and record actual results.

## Handoffs and open gates

M1:
- Use backend-issued camera credentials; do not construct session IDs.
- Viewer credentials are subscribe-only.
- Public camera-renewal route needs reviewed contract agreement.

M2:
- Reviewed branch 9c1f26d607f5fdff7ae7048690f80f905d601062 contains a
  lifecycle skeleton; subscriber connect raises ServiceNotReadyError.
- The pipe adapter and actual video subscription remain integration work.
- Backend does not duplicate visual inference, storage or retrieval.

Open:
- M1/M2 interface confirmation and real-component acceptance.
- Public publisher-renewal contract/route.
- Real-component validation of automatic cleanup reconciliation/retry.
- Actual expired-token rejection and stopped-room replay verification.
- Reviewed PR and merge into develop.

This checkpoint does not assert that Task #44 is fully accepted.

## Automatic retry verification

Nine retry-service tests and two application-lifecycle tests passed as
part of the latest complete 167-test run.

Configuration:
- SESSION_CLEANUP_RETRY_ENABLED=true
- SESSION_CLEANUP_RETRY_INTERVAL_SECONDS=5
- SESSION_CLEANUP_RETRY_BATCH_SIZE=4

The scheduler retries persisted stopping sessions and reuses confirmed
cleanup checkpoints. Application shutdown requests scheduler termination
before shutting down the coordinator.

Database connection/pool waits are configured to five seconds.
Cleanup transactions use a one-second lock timeout and five-second
statement timeout. These settings do not establish a strict end-to-end
deadline under every network or process failure.

Cross-member requirements are collected in
m3-w2-t1-integration-handoff.md. No real M1/M2 integration is claimed.
