# Task 48: current and historical evidence orchestration

## Scope

Backend orchestration only. Member 2 owns visual processing, storage,
retention, current-frame access and search algorithms.
No M2 source files are modified and no alternative search is implemented.
The feature branch starts from develop and includes Tasks 46/47 dependency
branches. Those dependency PRs must be accounted for during review.

## Implemented behavior

- Deterministic EN/FR current, recently-passed, historical and explicit
  relative-window intent classification.
- Original transcript and language preserved.
- Unsupported/ambiguous references request clarification rather than guessing.
- Explicit last-N time windows are anchored to question creation time.
- Supported relative windows are bounded to 24 hours.
- Current evidence must be no older than three seconds.
- Retrieval awaits an asynchronous adapter for at most two seconds.
- Current freshness is rechecked before persistence.
- Historical evidence cannot be newer than the question anchor.
- Empty results mean unavailable evidence, not proof that an object is absent.
- Cross-session, expired, deleted, missing-image and invalid-image results
  are rejected or excluded.
- JPEG/PNG content, dimensions and decoding are validated.
- Image bytes never appear in repr, API metadata or stored provenance.

The two-second asynchronous timeout is not a hard process deadline:
a blocking/non-cooperative provider can exceed it. Database waits and image
validation add time. Production adapter execution bounds require verification.

## Intent examples

| Question | Decision |
|---|---|
| What is in front of me? | Current view |
| What did the sign just say? | Recently passed, historical source |
| What was on that door earlier? | Historical memory |
| Signs in the last 5 minutes? | Explicit anchored window |
| What is that? | Clarification |
| What was on the door at 12:30? | Clarification; timezone/window unresolved |

Bare "Que dit ce panneau ?" also requires clarification under these
conservative rules. Recently-passed requests do not yet impose an agreed
numeric lookback window. M2/team agreement is required before production use.

## Persisted lifecycle

Speech completion sets retrieving with a pending handoff marker and releases
the speech lease. Reconciliation preserves that pending handoff while still
enforcing session, input and processing deadlines.
A retrieval worker claims the persisted handoff once.
Validated evidence advances to generating.
Ambiguity becomes failed/CLARIFICATION_REQUIRED with a safe message.
Unavailable evidence becomes failed/EVIDENCE_UNAVAILABLE.
Changed evidence becomes failed/EVIDENCE_CHANGED.
Session stop during retrieval cancels work without linking returned evidence.

Task 49 must implement the next-stage worker handoff and revalidate evidence
before VLM use. This task does not generate an answer or finish the Q&A.
The generating lease currently remains with the retrieval worker and will
expire if no next stage is connected.

## Database changes requiring shared review

Revision: 1dadda72c1a0, following 969850503757.

Nullable internal fields:
- questions.retrieval_metadata
- question_evidence.retrieval_rank
- question_evidence.similarity_score
- question_evidence.image_sha256

Existing public response fields are unchanged.
Evidence links use actual persisted completed frames from the owning session.
History follows retrieval rank, with stable fallback ordering for older links.
Matching persisted retries do not create duplicate links.
Scores are similarity/ranking metadata, not correctness probabilities.
Frame deletion cascades association removal; permitted non-sensitive
provenance remains without dangling frame references.

## Proposed M2 interface; agreement and implementation pending

backend/app/ai/retrieval_contract.py defines the proposed typed handoff.
RetrievalRequest carries session UUID, intent, original transcript/language,
anchor/window, top-k and explicit minimum score.
VisualEvidence carries actual persisted frame/session UUIDs, timestamps,
expiry, availability, normalized score, protected image bytes and annotations.

Minimum-score calibration and the normalized score meaning need M2 agreement.
Tests use 0.5 as a fixture threshold; it is not a validated production setting.

Available M2 MultimediaRetrievalService.search currently raises
ServiceNotReadyError. Its current interface does not supply the complete
typed handoff required here.
UnavailableM2Adapter fails honestly and supplies no fabricated evidence.

M2 #24/#25 must provide tested:
- Session-scoped current processed-frame access.
- Historical hybrid/time/keyword/object retrieval.
- Timestamp provenance and agreed recent lookback semantics.
- Availability/retention checks, including deletion in progress.
- Actual protected image bytes and associated OCR/object metadata.
- Stable score semantics, tie ordering and bounded execution.
- Real processed sample frames for integration verification.

Do not consume the ingestion queue as a substitute for a current-frame API.
Do not replace M2 search with backend SQL/search algorithms.

## Runtime and integration boundaries

RetrievalQueue is an injectable coordinator, not an enabled production worker.
Automatic production scheduling is intentionally not connected to a fake
provider. Wire it once the agreed real M2 adapter is available.
No successful real retrieval/VLM integration is claimed.
A stored image hash records supplied bytes; it does not independently prove
that an untrusted provider supplied the correct frame pixels. Real M2 image
identity/availability checks remain part of adapter acceptance.

M3 owns connecting and testing the provided M2 interfaces.
M1 owns consuming existing question/status/history and protected-media APIs.
Joint tests must cover real current/historical frames, scene transition,
deletion/expiry and mobile/dashboard consumption.
Full acceptance also requires reviewed PR merge into develop. Issue #48.

## Observed verification

- Full backend suite: 516 passed, 2 opt-in STT tests skipped,
  one dependency deprecation warning, 97.68 seconds.
- Empty-schema upgrade/check/downgrade/re-upgrade/check passed.
- Temporary verification schema removed.
- git diff --check passed.
- PostgreSQL tests use actual M2 ORM frame rows and generated image fixtures.
- Retrieval responses are controlled fakes; they are not real M2 search proof.

Reproducible commands with the dedicated test database:
python -m pytest backend/tests -q -x --tb=short
python -m backend.scripts.check_question_migrations

Raw images/audio, model weights and secrets are excluded from this work.
