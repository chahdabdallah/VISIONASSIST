# VISIONASSIST â€” Integration Decisions and Implementation Gates

**Status:** Provisional defaults for Sprint 1; team must validate against real SDKs, server and hardware.
**Related authorities:** [API](../contracts/API_CONTRACT.md), [database](../contracts/DATABASE_CONTRACT.md), [streaming](../contracts/STREAMING_CONTRACT.md), [ownership](CODE_OWNERSHIP.md).

This document closes planning ambiguities without falsely claiming that services or models are already implemented. Where hardware or SDK behavior is untested, the acceptance test is mandatory before freezing a version or performance target.

## A. One authority for each kind of state

- **Member 3 / FastAPI:** canonical authenticated session state, user access, authorization, issuing scoped LiveKit publisher/viewer/worker tokens, coordinating worker start/stop, question and answer lifecycle, deletion status.
- **Member 1 / LiveKit and clients:** actual media publication/subscription and client-facing transport/reconnect state. LiveKit track presence is an observation, not a substitute for session authorization.
- **Member 2 / vision worker:** actual frame reception, analysis, persistence, retrieval, queue/health metrics, clearing recent buffers and deleting visual evidence as authorized.
- All components refer to the same backend-created full UUID `session_id`. LiveKit room: `visionassist_<full_session_uuid>`. No separate client-generated session IDs.

## B. Trusted worker dispatch â€” baseline to implement

Implement a **server-side worker coordinator** (Member 3) with an explicit session-scoped start/stop interface. For a single-machine university demo, a locally managed vision worker process with an authenticated local IPC/process-control channel is an acceptable baseline; a second public FastAPI service is **not**. Member 2 exposes worker commands through a documented trusted internal interface. Deployment on separate machines requires a correspondingly secured transport and must not be improvised with an unauthenticated open port.

1. Backend creates and persists a `created` session and issues the scoped camera token.
2. Backend submits an idempotent `start(session_id, room_name, short_lived_worker_credential)` command to the trusted worker coordinator. The worker can join before camera publication and wait for the correct track.
3. Backend/LiveKit observation confirms the correct publisher is producing a usable video track before marking the session `active`.
4. Retrying `start` for the same running session must not launch another subscriber/pipeline. A worker crash must be observable and recoverable without duplicating frames.
5. A stop/deletion request changes state to `stopping`, revokes/blocks new work as appropriate, signals worker stop, ends media participation and finalizes state only after required cleanup conditions are met. A late reconnect cannot reactivate a stopped session.
6. Never place LiveKit signing secrets in Flutter, React or ordinary worker logs. Worker token expiry/retry and process restart are part of the Sprint 1â€“4 integration tests.

**Week 1 gate:** demonstrate real Android publisher + React subscriber + Python subscriber with authorized room credentials and a trusted worker start/stop round trip. Exact IPC implementation and SDK versions must be recorded in `docs/decisions/` once tested.

## C. Current versus historical visual questions

- **Current scene:** Member 2 makes a timestamped recent-frame retrieval interface available to Member 3, scoped to the active authorized session. An initial configurable **freshness target of <= 3 seconds** is proposed for a frame counted as current. It is a design threshold, **not a measured speed guarantee**.
- If no frame is fresh enough, Member 3 may briefly wait for a new observation, up to an initial configurable **2-second wait budget**, then answer with uncertainty or indicate the camera is unavailable. Do not silently substitute an old frame as the current scene.
- **Historical questions:** Member 3 calls Member 2's persisted time/keyword/object/semantic/hybrid retrieval and passes actual protected image bytes/references to the VLM. An answer citing `evidence_frame_ids` must use IDs of persisted frames, not fabricated IDs for volatile buffer entries.
- For both categories, the VLM must be supplied with actual image evidence where image-dependent visual details are claimed. OCR/object-text embeddings **alone** cannot prove arbitrary scene details.
- The backend should attach evidence timestamps where useful; do not assert navigational safety. If the frame is insufficient or unavailable, state uncertainty.

**Week 3 gate:** test 'What's in front of me?' using fresh live frames, 'What did the sign I passed say?' using stored historical frames, and no-evidence/stale-camera paths, in English and French.

## D. Evidence deletion â€” explicit baseline policy

**Choose hard deletion of visual media with graceful loss of evidence references.** For expired or explicitly deleted frames:

1. Member 3 authorizes deletion, and Member 2 immediately excludes affected frames from new retrieval results.
2. Delete protected frame images and derived/temporary versions; clear active session buffers where appropriate. Member 2 reconciles partial filesystem/database failures idempotently. Do not report deletion complete until cleanup is actually verified.
3. The multimedia records (`visual_frames`, `frame_ocr`, `frame_objects`, embeddings and related events) are deleted in valid FK order or via tested cascades.
4. **Question-to-frame evidence association rows are removed** when a referenced visual frame is deleted; `question_evidence.frame_id` must reference an existing frame (use a deliberate `ON DELETE CASCADE` from frame to link, or equivalent explicit transaction cleanup). Do not retain dangling FKs.
5. Questions and generated answers may be retained according to the separately documented Q&A retention policy, but the UI/API must no longer claim an unavailable image is accessible; derived `evidence_frame_ids` show only live associations. If a product requirement needs a visible 'evidence expired' indicator, store non-sensitive evidence-unavailable status without retaining a link to nonexistent media.
6. Full session deletion also removes or invalidates its associated Q&A according to the backend retention policy; access must be denied while deletion is pending, and repeated requests remain safe.

**Week 1 schema gate:** Members 2 and 3 test this FK/cascade choice on a clean PostgreSQL instance, and update the schema migrations together if needed. **Week 4 gate:** test expiry and deletion with question-evidence references and failed-file-delete retries.

## E. One shared Python/database build

- Use Python 3.11 for the backend and vision subsystems unless the Week 1 compatibility test proves a coordinated change necessary.
- Exactly one SQLAlchemy metadata/declarative base and one Alembic chain under `database/`. Member 3 integrates shared revisions. Member 2 owns visual models and supplies compatible revisions to that chain.
- Sessions and users must exist before frame FK migrations; visual frames must exist before question-evidence FK migrations.
- The `vision/` package must separate lightweight repository/retrieval imports from heavy inference/runtime imports. API startup must not initialize PaddleOCR, YOLOX and every vision model unnecessarily.
- Do not expose raw media files, database credentials or internal filesystem paths to clients.

## F. Local models, licensing and device capacity â€” open verification gate

The listed frameworks/models are **candidates, not validated combinations**. Before Sprint 1 closes, capture a compatibility matrix with: exact package versions, checkpoint names, actual model licenses, tested languages, dependency conflicts, download/setup steps, OS, CPU/GPU, RAM, expected concurrent processes and observed startup/inference latency.

Test together on the actual demonstration hardware: self-hosted LiveKit + Flutter/React clients + PostgreSQL/pgvector + Python vision worker (PaddleOCR, YOLOX, sentence-transformers) + FastAPI + local STT/VLM/TTS. Prove the **full runtime fits memory and can answer using real image evidence**. Keep an approved CPU-only configuration if feasible, but do not promise performance that was not measured.

Do not commit model weights, license-restricted assets, secrets or private media. Do not introduce an unapproved paid API. The bonus features must not delay essential functionality.

## G. Evaluation and final deliverable owners

- **Member 1:** accessibility/usability test with consented participants; mobile recording/audio playback; dashboard display and feedback collection interface/protocol. Record the participants' feedback without exposing identifying details.
- **Member 2:** frame-selection, OCR, detection, multimedia search quality, throughput/latency and storage/deletion evaluations.
- **Member 3:** bilingual STT accuracy, answer relevance/factual grounding/uncertainty and spoken-answer latency, with a labeled set of question+evidence+reference-answer cases; coordinate feedback summary with Member 1.
- **All three:** real-device end-to-end acceptance, README, short presentation with measured results, live demo, responsibilities table and Q&A readiness. The final presentation/release lead must be named on the board before Sprint 5.

A passing result must include the actual tested commit, hardware, model versions and measured outcomes. This document does not invent target accuracy or claim models are perfectly reliable.

## H. Non-negotiable acceptance tests

- One authorized camera publisher and multiple authorized subscribers receive real video concurrently.
- Voice in EN and FR passes STT â†’ evidence retrieval â†’ image-grounded VLM â†’ TTS with mobile playback.
- Image and OCR/object/time/semantic retrieval return session-scoped, timestamped evidence.
- Current-scene questions reject stale frames; historical queries retrieve stored evidence.
- Unauthorized users cannot view live rooms or protected media.
- Deletion invalidates stale image endpoints and question-evidence links, including after retries.
- Session stop/reconnect does not create duplicated worker pipelines.
- No facial recognition, claims of safe paths or unsupported confident answers.
- Final demo includes speed, search-quality, answer-accuracy and feedback results.
