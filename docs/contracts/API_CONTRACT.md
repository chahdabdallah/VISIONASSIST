# VISIONASSIST — Shared API & Integration Contract

**Project:** VISIONASSIST — An AI That Describes the World Out Loud  
**Contract version:** 1.0.0-draft  
**Status:** Proposed — requires approval from Members 1, 2 and 3  
**API prefix:** `/api/v1`  
**API owner:** Member 3  
**Consumers:** Member 1 mobile/dashboard and Member 2 vision subsystem

### Sprint 1 Implementation Status

This document defines the planned shared API interfaces. Not every endpoint described below has been implemented.

**Implemented in the Sprint 1 backend:**

- `GET /health` — backend health check.
- `POST /api/v1/auth/login` — development authentication.
- `GET /api/v1/sessions/{session_id}` — authenticated, owner-scoped session lookup.

**Defined by this contract but not yet implemented:**

- `POST /api/v1/sessions` — authorized session creation and publisher credentials.
- `POST /api/v1/sessions/{id}/stop` — coordinated session termination.
- `GET /api/v1/sessions/{id}/status` — aggregated component status.
- `DELETE /api/v1/sessions/{id}` — authorized session-data deletion.
- `POST /api/v1/sessions/{id}/viewer-token` — authorized dashboard viewer credentials.

Other documented endpoints remain subject to implementation and verification in their assigned tasks.

Member 3's development-only LiveKit token helper is not a public HTTP endpoint and does not replace the planned session/token APIs.

The React dashboard's TypeScript types describe the planned contract; they do not establish that the corresponding backend endpoints are available.

**Integration status:** The combined Sprint 1 branch contains the independent Flutter publisher, Python vision subscriber, React dashboard foundation and FastAPI foundation. Complete backend-coordinated live streaming remains unverified.

The pending interfaces must be implemented and tested before the complete end-to-end streaming acceptance requirements can be considered satisfied. Their deferral requires explicit team agreement.

---

## 1. Purpose

This document defines the shared architecture, public HTTP interfaces, JSON data formats, internal vision-retrieval boundaries, session rules, media access and integration responsibilities for VISIONASSIST.

It is the single authoritative contract for communication between:

- Member 1: Flutter Android application, React dashboard and LiveKit infrastructure.
- Member 2: Python vision worker, frame selection, OCR, object detection, PostgreSQL multimedia storage and retrieval.
- Member 3: FastAPI backend, session management, authentication/authorization, speech-to-text, visual question answering and text-to-speech.

All members must implement compatible interfaces.

No member may independently rename endpoints, change shared field types or create conflicting ownership without updating this contract through a reviewed pull request.

This contract describes planned interfaces. It does not imply that every endpoint is already implemented.

## 2. Fixed Architecture

```text
Flutter Android Application
    |
    | HTTPS: session requests, questions, answers
    |
    +------------------------> FastAPI Backend (Member 3)
    |                                 |
    |                                 | Internal Python Services
    |                                 v
    |                       Vision Retrieval (Member 2)
    |                                 |
    |                                 v
    |                        PostgreSQL + pgvector
    |                                 |
    |                        Protected Image Storage
    |
    | WebRTC camera publication
    v
Self-Hosted LiveKit (Member 1)
    |
    +-----------------------> React Dashboard Subscriber (Member 1)
    |
    +-----------------------> Python Vision Subscriber (Member 2)
                                      |
                                      v
                              Frame Selection
                                      |
                              OCR + Object Detection
                                      |
                              Semantic Embeddings
                                      |
                                      v
                               Multimedia Storage
```

### Architecture rules

1. Exactly one public REST API: Member 3's FastAPI application.
2. Member 1 owns Android, React and LiveKit deployment.
3. Member 2 owns the Python vision-processing and multimedia-retrieval implementation.
4. Member 3 owns external API endpoints, user/session authorization, AI orchestration, STT, VLM and TTS.
5. Flutter and React must never connect directly to PostgreSQL.
6. The browser and mobile application must never receive database credentials or LiveKit signing secrets.
7. Member 2 must not deploy a second independently maintained public FastAPI backend.
8. Media files must not be served as unrestricted public files.
9. Shared contracts must be defined before their dependent components are implemented.
10. All services must respect session ownership and lifecycle state.

## 3. Global API Conventions

### 3.1 Base path

All public backend endpoints use:

`/api/v1`

Example:

`POST /api/v1/sessions`

### 3.2 Data formats

- Ordinary requests: `application/json`.
- Ordinary responses: `application/json`.
- Audio question uploads: `multipart/form-data`.
- Protected image/audio responses: their actual media MIME type.
- Optional warning stream: `text/event-stream`.

### 3.3 Naming and data types

- JSON field names: `snake_case`.
- `session_id`: UUID string.
- `frame_id`: UUID string.
- `question_id`: UUID string.
- `user_id`: UUID string, internal or authenticated-context field.
- Timestamps: timezone-aware ISO 8601 UTC strings.
- Language values: `en`, `fr`.
- Confidence values: numeric values between 0 and 1 when the underlying model supplies this convention.
- IDs must remain strings in JSON.
- Nullable values use JSON `null`, not the string `"null"`.

Example timestamp:

`2026-11-09T15:30:00Z`

### 3.4 Standard error response

```json
{
  "error": {
    "code": "SESSION_NOT_FOUND",
    "message": "The requested session does not exist.",
    "request_id": "f4d88c0c-49fd-47c7-95b1-5e617853962a"
  }
}
```

Use appropriate HTTP codes:

- `400` — invalid request.
- `401` — authentication required or invalid.
- `403` — forbidden.
- `404` — record unavailable or not found.
- `409` — conflicting session state or duplicate operation.
- `413` — upload exceeds configured size.
- `415` — unsupported media type.
- `422` — semantically invalid request.
- `429` — request rate limit.
- `500` — unexpected server failure.
- `503` — required service temporarily unavailable.

Do not reveal internal filesystem paths, database credentials or model-stack traces to clients.

### 3.5 Authentication

Member 3 owns application authentication and authorization.

Protected requests use:

`Authorization: Bearer <access_token>`

The exact app access-token issuance mechanism must be finalized by Member 3 and approved before authenticated client integration.

Requirements:

- Every user session belongs to an authenticated user.
- Frame and question retrieval must verify that user's access to the session.
- Guessing or knowing a UUID never grants access.
- LiveKit credentials are distinct from backend authentication credentials.
- React and Flutter must use the same backend authorization model.
- Local-development authentication shortcuts must not be enabled in the final release.

## 4. Session Lifecycle

### 4.1 Session states

The canonical backend session states are:

- `created`
- `active`
- `stopping`
- `stopped`
- `failed`

Only Member 3 may authorize state transitions.

A stopped session must not restart accidentally when a disconnected camera reconnects.

### 4.2 Create session

`POST /api/v1/sessions`

Request:

```json
{
  "language": "en"
}
```

Response: `201 Created`

```json
{
  "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
  "status": "created",
  "language": "en",
  "created_at": "2026-11-09T15:30:00Z",
  "livekit": {
    "url": "wss://livekit.example.test",
    "room_name": "visionassist_2a32ffca-ec45-4dc0-a954-d480105364d1",
    "participant_identity": "camera_2a32ffca-ec45-4dc0-a954-d480105364d1",
    "access_token": "<short_lived_publish_token>"
  }
}
```

Requirements:

- Member 3 creates the backend session.
- Member 3 generates the required scoped LiveKit publisher token.
- Member 1's Flutter app uses the returned room and token.
- Member 2 receives authorized worker connection information through a trusted server-side mechanism.
- Member 1 must not construct independent session IDs.
- `created_at` and all later timestamps use UTC.

The LiveKit URL is an example, not a fixed deployment address.

### 4.3 Stop session

`POST /api/v1/sessions/{id}/stop`

Response:

```json
{
  "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
  "status": "stopping",
  "requested_at": "2026-11-09T15:45:00Z"
}
```

Behavior:

- The backend records the stop request.
- New publication/processing must stop according to the approved lifecycle.
- The vision worker clears its temporary session buffers.
- Pending questions are finalized or canceled according to their state.
- The session eventually becomes `stopped`.
- Retained historical frames may remain until expiration or explicit deletion.

Stopping a session is not equivalent to deleting its historical records.

### 4.4 Get session status

`GET /api/v1/sessions/{id}/status`

Response:

```json
{
  "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
  "status": "active",
  "stream": {
    "state": "connected",
    "camera_publishing": true
  },
  "vision_worker": {
    "state": "processing",
    "last_received_at": "2026-11-09T15:34:05Z",
    "last_processed_at": "2026-11-09T15:34:04Z",
    "processed_frame_count": 18,
    "queue_depth": 2
  },
  "ai_service": {
    "state": "ready"
  }
}
```

Allowed component health states:

- `starting`
- `ready`
- `connected`
- `processing`
- `disconnected`
- `degraded`
- `unavailable`
- `stopped`
- `error`

Only applicable values are used by each component.

Important: camera-stream connectivity and vision-worker health are separate states.

Never report a processing component as healthy solely because LiveKit is connected.

### 4.5 Delete session data

`DELETE /api/v1/sessions/{id}`

Response: `202 Accepted`

```json
{
  "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
  "deletion_status": "pending"
}
```

Member 3 owns the authorized external deletion request.

Member 2 owns the internal visual-media deletion implementation.

Requirements:

- Stop active processing before completing deletion.
- Remove selected images and associated visual records.
- Remove or invalidate embeddings.
- Remove expired temporary media.
- Ensure deleted frames no longer appear in retrieval.
- Ensure question evidence references cannot grant access to deleted images.
- Make repeated deletion safe.
- Track asynchronous deletion until completion.

The client must not treat `pending` as completed deletion.

## 5. LiveKit Authorization and Viewer Access

### 5.1 Viewer token

`POST /api/v1/sessions/{id}/viewer-token`

Response:

```json
{
  "livekit": {
    "url": "wss://livekit.example.test",
    "room_name": "visionassist_2a32ffca-ec45-4dc0-a954-d480105364d1",
    "participant_identity": "dashboard_2a32ffca-ec45-4dc0-a954-d480105364d1_4c4d3f",
    "access_token": "<short_lived_subscribe_token>"
  },
  "expires_at": "2026-11-09T15:50:00Z"
}
```

Requirements:

- Member 3 verifies authorization.
- Viewer tokens permit only the required room and subscription permissions.
- The browser must not receive LiveKit server signing secrets.
- Token expiration and renewal must be supported.
- Camera publisher and dashboard viewer identities must be distinct.

### 5.2 Vision-worker tokens

Vision-worker credentials are server-to-server and are not exposed through public dashboard or mobile endpoints.

The trusted credential mechanism must identify:

- Authorized backend session ID.
- LiveKit room.
- Worker participant identity.
- Subscription scope.
- Token expiration.

The worker must not publish camera video or join unrelated sessions.

## 6. Audio Question Submission

### 6.1 Submit spoken question

`POST /api/v1/questions/audio`

Content type:

`multipart/form-data`

Required fields:

- `session_id`: UUID string.
- `language`: `en` or `fr`.
- `audio`: recorded question file.
- `client_request_id`: client-generated UUID for idempotency.

Supported baseline audio format:

- WAV.
- PCM mono.
- 16 kHz preferred recording format.
- Alternative recording formats require explicit approval and documented backend decoding support.

The mobile app may record at the device's supported native rate if the agreed client/backend pipeline converts it correctly before STT.

Response: `202 Accepted`

```json
{
  "question_id": "30bd443f-2cdf-4fb6-96d0-fe7785f70c72",
  "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
  "status": "queued",
  "language": "en",
  "created_at": "2026-11-09T15:35:00Z"
}
```

Requirements:

- Member 3 validates the session and user.
- Maximum upload size and accepted media MIME types are documented.
- Duplicate submissions with the same `client_request_id` must not create duplicate questions within the agreed deduplication scope.
- Backend speech recognition runs on the submitted audio.
- Processing occurs without requiring a single long-lived HTTP request.
- Member 1 must show pending/processing states.
- A failed question must not appear as successfully answered.

## 7. Question Processing and Answers

### 7.1 Question status

Canonical question states:

- `queued`
- `transcribing`
- `retrieving`
- `generating`
- `synthesizing`
- `completed`
- `failed`
- `canceled`

### 7.2 Retrieve one question

`GET /api/v1/questions/{id}`

Response:

```json
{
  "question_id": "30bd443f-2cdf-4fb6-96d0-fe7785f70c72",
  "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
  "status": "completed",
  "language": "en",
  "transcript": "What did the sign say?",
  "answer_text": "The earlier sign appears to say Room 204.",
  "uncertain": false,
  "evidence_frame_ids": [
    "6ef3575f-927d-49de-ac51-18edc363dd67"
  ],
  "audio_url": "/api/v1/questions/30bd443f-2cdf-4fb6-96d0-fe7785f70c72/audio",
  "created_at": "2026-11-09T15:35:00Z",
  "completed_at": "2026-11-09T15:35:05Z",
  "error": null
}
```

Rules:

- The backend must generate answers using retrieved visual evidence.
- It must not invent an object, sign or text without support.
- Weak evidence must trigger uncertainty.
- The backend must never declare that the environment is safe.
- Answers should be short and suitable for spoken presentation.
- Member 1 uses `answer_text` for display and the returned audio endpoint for playback.
- `evidence_frame_ids` must identify real relevant stored frames.
- On failure, `answer_text`, `audio_url` and `completed_at` may be `null`.
- The response is scoped to the authenticated user's accessible session.

### 7.3 Retrieve question audio

`GET /api/v1/questions/{id}/audio`

Response:

- Authorized audio media response.
- Actual MIME type must be declared.
- The backend owns TTS generation and media protection.
- The mobile application owns playback, pause/stop and replay.
- Access must fail if the requester is unauthorized or the audio has been deleted.

### 7.4 Question history

`GET /api/v1/questions?session_id={session_id}&limit=20&cursor={cursor}`

Response:

```json
{
  "items": [
    {
      "question_id": "30bd443f-2cdf-4fb6-96d0-fe7785f70c72",
      "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
      "status": "completed",
      "language": "en",
      "transcript": "What did the sign say?",
      "answer_text": "The earlier sign appears to say Room 204.",
      "uncertain": false,
      "evidence_frame_ids": [
        "6ef3575f-927d-49de-ac51-18edc363dd67"
      ],
      "created_at": "2026-11-09T15:35:00Z"
    }
  ],
  "next_cursor": null
}
```

Pagination must be stable and scoped to the authorized session.

## 8. Stored Multimedia Frames

### 8.1 List frames

`GET /api/v1/frames?session_id={session_id}&limit=20&cursor={cursor}`

Optional filtering:

- `start_time`
- `end_time`

Response:

```json
{
  "items": [
    {
      "frame_id": "6ef3575f-927d-49de-ac51-18edc363dd67",
      "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
      "captured_at": "2026-11-09T15:34:45Z",
      "processing_status": "completed",
      "width": 1280,
      "height": 720,
      "image_url": "/api/v1/frames/6ef3575f-927d-49de-ac51-18edc363dd67/image",
      "ocr": [
        {
          "text": "Room 204",
          "confidence": 0.94,
          "bounding_box": [100, 80, 320, 140]
        }
      ],
      "objects": [
        {
          "label": "door",
          "confidence": 0.82,
          "bounding_box": [70, 30, 500, 690]
        }
      ]
    }
  ],
  "next_cursor": null
}
```

Notes:

- Numerical scores are illustrative examples, not expected benchmark results.
- The object label is only valid when supported by the chosen detection model.
- Bounding boxes use the stored image's original pixel coordinate system.
- A box is `[x_min, y_min, x_max, y_max]`.
- Empty OCR and object collections use `[]`.

### 8.2 Get frame details

`GET /api/v1/frames/{id}`

Returns the same frame representation as one item above.

The backend must authorize access through the owning session.

### 8.3 Get protected frame image

`GET /api/v1/frames/{id}/image`

Returns protected image bytes.

Requirements:

- Member 3 checks session access.
- Member 2 provides storage lookup and image content through the internal repository.
- Raw filesystem paths are never returned.
- Deleted or expired frames are unavailable.
- HTTP responses use appropriate image MIME types.
- Responses must not permit unintended public caching of private visual data.

The frontend should load the media using an authorization-compatible mechanism. An ordinary unauthenticated `<img>` URL is insufficient when the backend requires a bearer token.

### 8.4 Frame timeline ordering

The canonical timeline ordering is:

`captured_at DESC, frame_id DESC`

The cursor must preserve this ordering.

Members 1, 2 and 3 must agree on cursor serialization and validation before implementing pagination.

The provisional current-evidence freshness and image-grounding rules are fixed in `docs/architecture/INTEGRATION_DECISIONS.md`; they require real-device validation before acceptance.

## 9. Current Versus Historical Visual Evidence

The system has two evidence categories.

### Current-scene evidence

- A recent, short-lived, session-scoped camera observation.
- May be held in Member 2's bounded memory buffer.
- Must include an actual observation timestamp.
- Must expire according to the agreed recent-frame policy.
- Must not be mislabeled as permanently stored.
- Must not be presented as current after it becomes stale.

### Historical evidence

- A persisted selected frame.
- Has a stable database `frame_id`.
- Can be retrieved by time, OCR, object labels and semantic meaning.
- May be linked to Q&A history.
- Must follow retention and deletion rules.

Member 3 selects the appropriate evidence mode based on the user's question.

Member 2 supplies actual evidence and metadata.

When an answer requires a durable `evidence_frame_ids` reference, the referenced frame must exist in persistent storage.

A volatile current frame without a persisted record must not be assigned a fabricated permanent frame ID.

## 10. Internal Member 2 → Member 3 Interfaces

Member 2 exposes internal Python interfaces, not new public HTTP routes.

Required retrieval methods:

```python
get_frame(frame_id, session_id)

list_frames(session_id, limit, cursor, filters)

search_by_time(session_id, start_time, end_time, limit)

search_by_keyword(session_id, query, limit)

search_by_objects(session_id, labels, limit)

search_semantic(session_id, query, limit)

search_hybrid(session_id, query, time_window, limit)
```

Also required:

- Fetch image bytes for an authorized backend operation.
- Fetch OCR regions.
- Fetch object detections.
- Retrieve recent valid evidence for an active session.
- Report vision-worker status.
- Delete visual data for a session after backend authorization.
- Clear temporary session buffers.

### Internal evidence record

At minimum:

```json
{
  "frame_id": "6ef3575f-927d-49de-ac51-18edc363dd67",
  "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
  "captured_at": "2026-11-09T15:34:45Z",
  "ocr_text": ["Room 204"],
  "objects": ["door"],
  "image_ref": "protected-storage-reference",
  "retrieval_score": 0.78,
  "match_signals": ["ocr", "semantic"],
  "processing_status": "completed"
}
```

The internal `image_ref` is backend-only and must not be exposed as a filesystem path in a public response.

Member 3 must authorize the session before invoking these operations.

The final Python types should be documented and shared, rather than independently redefined in two packages.

## 11. Processing Status and Error Handling

The vision system's canonical frame-processing states:

- `pending`
- `processing`
- `completed`
- `failed`

The database must distinguish a successfully processed frame with no OCR/detections from a frame whose processing failed.

The status model should not imply that all camera frames are persisted.

Worker failures must not cause a camera session to continue indefinitely after backend termination.

## 12. Database Ownership and Shared Migrations

All server-side components use the same PostgreSQL database.

### Member 2 ownership

- `visual_frames`
- `frame_ocr`
- `frame_objects`
- `vision_processing_events`
- Visual embedding storage
- Multimedia query indexes
- Frame-image storage

### Member 3 ownership

- User/account records where required
- Session records
- Question records
- Answer records
- Question-to-frame evidence associations
- Backend authorization and API state

### Mandatory migration rules

1. There must be one coordinated Alembic migration environment/history for the shared database.
2. New session tables must exist before migrations that add foreign keys referencing them.
3. No duplicated session, question or frame tables.
4. No independent conflicting migration heads may reach `develop`.
5. Shared schema changes require review from both Member 2 and Member 3.
6. All migrations must be testable on a clean database.
7. The shared SQLAlchemy model naming and metadata conventions must be approved before the first migration.

**Migration integration owner:** Member 3, with Member 2 responsible for reviewing multimedia-table migrations.

## 13. Multimedia Retention, Privacy and Deletion

- The default retention period must be configurable.
- The final policy must be approved and documented.
- Member 2 removes expired visual records and files.
- Member 3 coordinates session and Q&A evidence relationships.
- Deleting an image must make that image unavailable from the public media endpoint.
- No deleted frame may be returned by temporal or semantic retrieval.
- Temporary session buffers must be cleared when appropriate.
- No facial-recognition functionality is permitted.
- Tests involving identifiable people require consent.
- The system must never tell the user that a route or environment is safe.
- Authentication tokens, audio content and private frame content must not be placed in ordinary debug logs.

## 14. Optional Proactive Warning Events

The bonus warning feature is optional and must not block mandatory functionality.

Proposed endpoint:

`GET /api/v1/sessions/{id}/alerts/stream`

Transport: authenticated Server-Sent Events when supported by the final client architecture.

Example event payload:

```json
{
  "alert_id": "4e517759-1f93-4866-b00c-b67a5953cc8d",
  "session_id": "2a32ffca-ec45-4dc0-a954-d480105364d1",
  "created_at": "2026-11-09T15:39:00Z",
  "message": "A closed door may be visible ahead.",
  "language": "en",
  "severity": "informational",
  "evidence_frame_ids": [
    "6ef3575f-927d-49de-ac51-18edc363dd67"
  ]
}
```

Rules:

- Disabled by default until tested.
- Session-scoped and authorized.
- No duplicate alert flooding.
- Does not interrupt mandatory voice interactions improperly.
- Never claims a path is safe.
- Generic object detection alone must not be treated as proof of distance, imminent collision or navigational safety.
- Client audio playback behavior must be coordinated with Member 1.

## 15. Error and Offline Behavior

### Mobile application

- Handle backend unavailability.
- Handle LiveKit disconnect/reconnect.
- Handle expired tokens.
- Handle microphone/camera permission failures.
- Handle delayed AI responses.
- Prevent duplicate question submission.
- Avoid replaying stale results as new responses.

### React dashboard

- Display accurate stream status.
- Distinguish worker failure from stream disconnection.
- Handle empty frame history.
- Handle expired/deleted media.
- Handle unauthorized session access.
- Use real backend results rather than production mocks.

### Vision worker

- Keep ingestion nonblocking.
- Use bounded buffers and inference concurrency.
- Handle OCR/detection/embedding failures.
- Respect stopped/deleted sessions.
- Avoid duplicate storage operations.
- Recover from temporary database or streaming interruptions safely.

## 16. Shared Acceptance Tests

The contract is approved only after the team verifies these integration scenarios against the implemented APIs.

1. Flutter creates a session and receives a scoped LiveKit publisher token.
2. Android publishes camera video.
3. React receives an authorized LiveKit viewer token.
4. Python vision worker subscribes to the same authorized session.
5. Selected frames reach PostgreSQL with valid `session_id` and `frame_id`.
6. Flutter submits an English audio question.
7. Flutter submits a French audio question.
8. FastAPI reports the correct question-processing status.
9. Member 3 retrieves actual visual evidence from Member 2.
10. Member 3 returns a grounded answer with a valid evidence frame ID.
11. Flutter plays the actual backend-generated spoken answer.
12. React displays stored frames and metadata.
13. React displays real question/answer history.
14. The backend rejects access to another user's session.
15. Deleting a session removes its permitted visual data and protects former evidence links.
16. Missing evidence produces a truthful uncertainty response.
17. Session termination stops LiveKit/worker activity according to the agreed lifecycle.
18. No public API returns raw database credentials or filesystem paths.

## 17. Contract Change Control

All contract changes must:

1. Be proposed in a pull request targeting `develop`.
2. State which existing interfaces are affected.
3. Identify the responsible owner.
4. Include updated request/response examples.
5. Update dependent tests.
6. Be reviewed by Members 1, 2 and 3 when cross-member behavior changes.
7. Be reflected in Member 3's FastAPI-generated OpenAPI schema once implemented.

Breaking changes must be versioned and coordinated.

Do not silently change shared API field names in feature branches.

## 18. Approval Checklist

### Member 1

- [ ] Flutter session and token responses approved.
- [ ] Audio upload and question polling approved.
- [ ] Answer audio delivery approved.
- [ ] React frame/timeline responses approved.
- [ ] Viewer-token and status responses approved.
- [ ] Accessibility and privacy implications reviewed.

### Member 2

- [ ] UUID and timestamp conventions approved.
- [ ] Vision-worker integration approved.
- [ ] Frame and OCR/object schemas approved.
- [ ] Protected media handling approved.
- [ ] Internal retrieval interfaces approved.
- [ ] Database migration ownership approved.
- [ ] Retention/deletion responsibilities approved.

### Member 3

- [ ] Session and authentication architecture approved.
- [ ] API paths and request/response types approved.
- [ ] LiveKit token-generation rules approved.
- [ ] Question-processing lifecycle approved.
- [ ] Internal vision-retrieval integration approved.
- [ ] Q&A evidence references approved.
- [ ] Shared database migrations approved.
- [ ] Authorization and deletion behavior approved.

## 19. Final Contract Rule

No member may consider shared integration complete until the implemented API responses, internal service methods, database schema and client expectations match this approved contract.

When the contract changes, update the documentation, implementations and integration tests together.

**This document becomes binding only after the three members approve its pull request.**
