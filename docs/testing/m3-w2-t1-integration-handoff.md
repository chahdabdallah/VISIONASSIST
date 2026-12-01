# Task 44 — Pending M1/M2 Integration Handoff

Status: Pending coordination and real integration. No teammate approval implied.
Related issue: #44.
Implementation evidence: m3-w2-t1-session-livekit.md.

## Member 1 — LiveKit, Android and React

Provide:
- Actual self-hosted LiveKit URL and supported server version.
- Backend signing credentials through a private channel.
- Actual Android publisher and React subscriber for integration testing.

Use:
- Authenticated POST /api/v1/sessions with language en or fr.
- Returned session UUID, room, camera identity and publisher token unchanged.
- POST /api/v1/sessions/{id}/viewer-token for subscribe-only dashboard access.
- GET /api/v1/sessions/{id}/status for separate component health.
- POST /api/v1/sessions/{id}/stop; stopping is not completed cleanup.

Pending shared API decision:
- The current contract has no public publisher-token renewal endpoint.
- Internal owner/state-guarded camera renewal is implemented and tested.
- Agree on the endpoint and response through a reviewed contract change
  before exposing it. Do not misuse viewer-token for publisher renewal.

Real tests required:
- Android publication and React subscription using backend credentials.
- Disconnect/reconnect, token expiry and denied renewal after stop.
- Invalid/wrong-room credentials and delayed reconnect.
- Stop disconnects actual participants.

## Member 2 — Worker Adapter

Reviewed source: 9c1f26d607f5fdff7ae7048690f80f905d601062.
The reviewed worker is a lifecycle skeleton; connect raises ServiceNotReadyError.

Provide an approved adapter executable and exact launch command.
WORKER_COMMAND remains unset until that adapter exists and is agreed.
python -m vision.worker is not currently a compatible JSON-lines adapter.

Proposed private protocol:
- UTF-8 JSON lines over child stdin/stdout.
- start: request/session UUID, room, vision identity, server URL,
  scoped token and timezone-aware expiry.
- stop/status: request/session UUID.
- Replies must match both UUIDs.
- stdout is reserved for protocol messages.
- No signing secrets, private frames or credentials in logs.
- Adapter must clean up and exit on parent-pipe EOF.
- No untracked child processing processes.

Report truthful worker state, UTC timestamps, processed count and queue depth.
To verify usable video, report:
- camera_frame_received=true only after decoding a usable camera frame.
- camera_publisher_identity=camera_<full_session_uuid>.
- last_received_at as a timezone-aware capture/receipt observation.

Stop acknowledgment:
- state=stopped and cleanup_complete=true only after subscriptions stop,
  buffers are cleared and required worker resources are released.

Credential scope:
- Room visionassist_<full_session_uuid>.
- Worker identity vision_<full_session_uuid>.
- Subscribe-only, no video/data publishing or room administration.

Use the existing shared application database; do not introduce another
database or migration history. Map VISION_DATABASE_URL to the authorized
shared configuration privately. Coordinate package compatibility before
combining environments.

## Joint Real-Component Acceptance

- Same UUID and room across backend, camera, viewer and worker.
- At most one processing subscription per session.
- Actual frame receipt activates camera status truthfully.
- Camera, worker and AI health remain independent.
- Stop prevents renewed backend processing and releases resources.
- Test recovery, stale observations, expiry and wrong-user access.
- Record versions, commands, outcomes and remaining limitations.

Self-hosted LiveKit does not immediately revoke previously issued JWTs.
Room deletion disconnects current participants but does not prove that an
old token cannot rejoin before expiry. Verify and document this replay window.
Never reactivate stopped processing because of a late participant event.

## Boundary

This handoff records deferred integration work; it is not proof of completion.
The PR and issue must clearly distinguish tested backend behavior from pending
real integration. Final task acceptance still requires the named components.
