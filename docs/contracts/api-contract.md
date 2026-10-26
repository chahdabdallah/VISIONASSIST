# API Contract — initial proposal (requires Week 1 approval)

Prefix: `/api/v1`. JSON identifiers are UUID strings. Timestamps ISO 8601 UTC. Language: `en` or `fr`.

- `POST /sessions` -> returns session ID and approved session credentials/room metadata.
- `POST /sessions/{id}/stop` -> terminates session.
- `GET /sessions/{id}/status` -> reports camera/worker/AI states separately.
- `POST /questions/audio` -> multipart audio, session_id, language hint; STT -> retrieval -> answer -> audio.
- `POST /questions/text` -> session_id, question, language (testing/accessibility).
- `GET /questions?session_id=&cursor=` -> paginated question history.
- `GET /frames?session_id=&cursor=` -> paginated frame metadata.
- `GET /frames/{id}` -> authorized frame metadata/media reference.
- `POST /search` -> authorized time/semantic retrieval endpoint.
- `DELETE /sessions/{id}/data` -> deletes retained personal media and metadata.

## Question text example
Request:
```json
{"session_id":"00000000-0000-4000-8000-000000000001","question":"What did the door say?","language":"en"}
```
Response shape (provisional):
```json
{"question_id":"00000000-0000-4000-8000-000000000002","status":"answered","answer":"The sign appears to say Room 204.","language":"en","frame_ids":["00000000-0000-4000-8000-000000000003"],"audio_url":"/api/v1/questions/00000000-0000-4000-8000-000000000002/audio"}
```
Statuses: `answered`, `uncertain`, `failed`. Uncertainty should preserve evidence references where available, not invent visual facts.
Error schema: `{"code":"...","message":"...","request_id":"..."}`. Enforce authorized sessions and never expose raw filesystem paths or signing secrets.

These are contracts to approve with all owners before implementation, not claims that endpoints currently exist.
