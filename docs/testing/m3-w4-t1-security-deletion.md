> **Integration status:** This is Member 3's handoff report from her task branch,
> not a claim that all of its code was applied here. The current project has the
> exact-origin CORS and private-response protections plus its authorization
> regression checks. The current API has no session DELETE route (it returns
> 405); this report's candidate branch returned 503. No proposed deletion schema,
> migration, scheduler, or DELETE workflow was activated in this integration.
> Deletion remains gated pending the contract and cross-member decisions below.

# M3-W4-T1 / Task #50: final backend security, deletion and recovery report

Date: 2026-11-10. Base: `25340a3`. Branch:
`feature/m3-w4-t1-implement-authorization-hardening-privacy-`.
All changes remain uncommitted. No Task #49 changes were imported. No shared
contract, migration, metadata registration, Member 2 model/storage, client or
LiveKit infrastructure file was changed.

**Production DELETE still returns 503.** The default setting is
`SESSION_DELETION_ENABLED=false`, and the required durable journal is absent
from the current approved migration chain. Enabling without the proposed schema
also returns 503. No schema is created automatically. The production PostgreSQL
provider and scheduler are now implemented and tested against the exact proposed
schema in disposable databases; they are no longer just fake-adapter logic.
This does not mean the proposed schema or external integrations are approved.

## Independent handoff summary

The [send-ready approval request and clause map](m3-w4-t1-approval-proposal.md#send-ready-approval-request-to-the-team-owner)
identify the three required decisions: the unapplied journal migration/mapping,
completion semantics on the existing status route, and explicit retention policy.
The [exact patch](m3-w4-t1-proposed-shared.patch) remains review material.
Task #50 is **not fully accepted** while production DELETE remains 503 and the
real M2/M1 acceptance cases are outstanding. This final handoff updates only
this report and the approval proposal; recorded implementation test counts below
are from the preceding implementation run, not a fresh run of unchanged code.

### Why 503 remains, and the exact transition to durable 202

The owner-only DELETE handler calls `begin_deletion`; the concrete provider's
`begin` refuses acceptance unless `SESSION_DELETION_ENABLED` is true and the
shared PostgreSQL journal is present with the expected shape. The current default
is false, the approved chain ends at `1dadda72c1a0`, and `50deletion01` has not been
applied. The refusal occurs before stop/lease mutations. An unauthenticated or
other-owner request still receives its authentication/authorization error rather
than permission to request deletion. Schema/DB failures never justify 202.

After recorded approval, M3 integrates the exact mapping/registration/revision,
implements the approved status representation and retention decisions, wires the
real M2 acknowledgement, verifies the checklist below, and explicitly sets
`SESSION_DELETION_ENABLED=true` before restarting the backend. Settings are cached;
editing an environment value alone is not activation of a running process.

Then an authorized DELETE locks the owning session, durably inserts/reuses intent,
records stop and pending-question cancellation in the **same PostgreSQL
transaction**, and commits before returning the existing 202/pending body. The
lifespan scheduler reads that committed journal, retries interrupted work and
persists backend/visual checkpoints. No process-local flag or background-task
launch substitutes for that commit. A lost COMMIT acknowledgement may produce an
error for that attempt; a retry consults durable state and does not duplicate intent.

The proposed owner-only status field is null before deletion, pending while any
required phase is unfinished, and completed only after both verified checkpoints.
Repeated DELETE retains its pending **acceptance** body even after completion;
that interpretation requires the explicit API approval described in the proposal.
The field is not implemented/exposed yet. Installing schema and enabling the flag
can mechanically accept durable pending requests without M2, but cannot make them
complete. Production rollout must not mistake that intermediate state for joint
acceptance or enable a client workflow that cannot observe approved completion.

### Post-approval implementation and verification checklist

These are future steps, **not actions performed by this handoff**. Perform DB
verification inside Ubuntu WSL against newly generated disposable PostgreSQL
databases with pgvector, isolated synthetic records and temporary private media.
Never run downgrade, schema-damage or crash fixtures against an application DB.

1. **Record scope and decisions.** Capture M2/M3 schema approval; M1/M2/M3 status
   review; retention durations, units, anchors and deletion override; designated
   M2 adapter/M1 client owners. Cite API §4.4–4.5, §12 rules 1/4/5/6, §13, §17;
   Database §2/§9; Integration Decisions §D.2/4/5/6; Ownership §6/§11. Keep the
   current feature branch and Task #49 exclusion. Check that the actual head is
   still `1dadda72c1a0`; coordinate any changed parent instead of creating a fork.
2. **Integrate only the approved patch.** Run `git apply --check` first, then
   apply the approved revision, backend mapping and `database/models.py` import
   through the team's reviewed process. Implement the approved optional field in
   `SessionStatusResponse` and the existing owner-only handler; update approved
   contract examples, dependent tests and OpenAPI. No new endpoint/lifecycle enum.
3. **Adapt tests to a migrated journal.** Current `test_durable_deletion.py::durable`
   installs proposed SQL and drops the table for each test. Change it to use the
   newly migrated journal and isolate its synthetic rows. Move the missing-table
   and damaged-schema tests to their own disposable DB or rollback-safe schema
   fixture. Otherwise the current runner will hit duplicate-table/drop-table
   conflicts after the patch is applied. Keep current proposed-DDL evidence
   separate from verification of the actual approved Alembic revision/mapping.
4. **Verify migrations and metadata on empty data.** From an empty disposable DB,
   upgrade through the existing head and new head; verify exactly one head. On an
   empty journal, downgrade to `1dadda72c1a0`, re-upgrade and verify columns,
   defaults, owner/session FK, paired lease/completion checks and partial retry
   index. Run Alembic `check`: allow no new journal/mapping drift. Record the
   pre-existing M2 HNSW drift separately for its owner, not as permission to edit it.
5. **Verify populated rollback safety.** Commit a synthetic owner/session deletion
   via the real provider; attempt downgrade to `1dadda72c1a0` and require failure
   from the tombstone-preservation guard. Confirm the new revision, journal and
   revocation still exist. Drop only that disposable DB for teardown. Operational
   rollback uses the enablement flag and preserves tombstones; false also pauses
   the recovery loop after restart, so explicitly plan resumption of pending work.
6. **Re-run concrete durability and retries.** Verify missing/malformed schema
   refuses 202 without state mutation; enabled migrated schema returns 202 only
   after commit; repeated requests preserve the original timestamp; disabling
   acceptance preserves revocation. Kill acceptance/claim processes, reclaim
   expired leases, test competing workers, DB rollback after file removal,
   partial media failure, scoped orphans, legacy-orphan pending behavior and
   batches exceeding 20 questions. Confirm restart resumes the durable journal.
7. **Verify authorization and cancellation.** Test owner/other-owner/expired and
   wrong-purpose tokens across session, history, frame/image/audio and credential
   routes. Pending/completed tombstones must deny linked data and new work.
   Confirm STT/retrieval/generation/TTS process exit, child-side authorization,
   shared/exclusive work locks, late startup and concurrent stop/write fencing.
   Check CORS with approved origins, traversal, media revocation and safe logs.
8. **Verify actual M2 handoff and FK/file failures.** Wire only its approved
   session-scoped adapter in `get_visual_deletion_adapter`. With real selected
   images, derived files, embeddings, buffers and evidence associations, verify
   retrieval exclusion and physical cleanup. Missing/False/error/timeout must
   stay pending. Crash after visual success but before acknowledgement commit;
   retry must verify safely. Confirm no dangling `QuestionEvidence` references
   and no independent backend image deletion. Do not certify this with mocks.
9. **Verify status and retention with M1/M2.** On the existing status route test
   null/pending/completed, other-owner denial, and pending through each missing
   acknowledgement. M1 must treat 202 as pending, 503 as unavailable, clear revoked
   client media/history and handle token expiry/replay. Apply only the approved
   backend durations/anchors; test expiry boundaries, active jobs, repeat cleanup
   and failures. Add the approved Q&A expiry implementation/tests; replace the
   inherited visual-validity fallback only with M2's approved availability signal.
10. **Run full suites and rollout checks.** Use the adapted isolated Ubuntu runner,
    focused files and full Windows suite; record pass/fail/skip totals, warnings,
    actual migration results and separately owned drift. Measure real-model/device
    behavior, set approved CORS/worker/storage configuration, enable/restart the
    intended single-coordinator deployment and confirm the recovery loop is alive.
    Start with a synthetic owner session and verify durable 202 through actual
    status completion. Run Git checks and re-audit file ownership. Joint Task #50
    acceptance requires these real integrations; handoff/test passes alone do not.

For step 4, after approval and test-fixture adaptation, the migration command
sequence **inside Ubuntu** is:

```bash
# DATABASE_URL must already target a newly generated disposable test database.
python -c 'import os; from sqlalchemy.engine import make_url; assert make_url(os.environ["DATABASE_URL"]).database.startswith("visionassist_task50_test_")'
python -m alembic -c database/alembic.ini heads
python -m alembic -c database/alembic.ini upgrade 1dadda72c1a0
python -m alembic -c database/alembic.ini upgrade head
python -m alembic -c database/alembic.ini current
# Empty journal only; use a separate DB for step 5's expected refusal.
python -m alembic -c database/alembic.ini downgrade 1dadda72c1a0
python -m alembic -c database/alembic.ini upgrade head
python -m alembic -c database/alembic.ini check
```

Keep migration/DB commands in WSL. The recorded runner's current proposal mode
does not itself execute this downgrade/re-upgrade sequence or the unapplied ORM
mapping; those checks remain post-approval work.

### Remaining actions by owner

| Owner | Exact remaining action | Completion evidence |
| --- | --- | --- |
| Team owner with M2/M3 | Record schema approval and journal/tombstone lifecycle; coordinate the existing migration chain | Approved exact patch/revision parent; no conflicting head |
| Team owner with M1/M2/M3 | Approve existing status-route field, repeated DELETE interpretation and retention/expiry anchors | Reviewed examples, explicit durations/override and responsible owners |
| M3 activation | Integrate approved revision/mapping/metadata, adapt migrated-schema tests, implement approved status/OpenAPI and Q&A policy, configure/restart recovery, wire only the approved M2 adapter | Empty/populated migration checks, real DB retry/revocation tests, live durable 202 and approved status completion |
| M3 availability integration | Replace inherited evidence-validity fallback after M2 supplies approved metadata; preserve backend media authorization and consent boundary | Real expiry/availability tests; no invented duration or consent field |
| M2 visual cleanup | Supply bounded idempotent verified session cleanup, producer/buffer/retrieval fencing, file/record/embedding/event reconciliation and expiry metadata | Real partial-file/DB failure and restart tests with evidence FK integrity; acknowledgement only after physical cleanup |
| M2/schema owner | Resolve or explicitly track existing HNSW metadata drift separately | Reviewed M2 correction and independent Alembic result |
| M1 frontend/infrastructure | Implement approved status polling and pending/503 handling, revoke cached media/history, bearer-compatible media, origins and LiveKit stop/expiry/replay behavior | Actual mobile/dashboard/camera/viewer tests using the same backend session UUID |
| M3 and team runtime owners | Measure real STT/VLM/TTS/resource behavior and document separate model-server cancellation limits | Actual models/hardware and observed results, not synthetic-process claims |

## A. Completed and verified Member 3 implementation

- Owner checks, access-token expiry/purpose, scoped camera/viewer credentials,
  private media delivery, traversal protection and configured CORS were audited.
- A concrete PostgreSQL journal provider implements atomic, idempotent acceptance,
  sticky revocation and internal progress. Schema shape is checked before use.
  Disabling acceptance never ignores installed tombstones. Database/schema errors
  fail closed rather than restoring access.
- A production recovery scheduler is wired to application lifespan when enabled.
  It claims committed work with session-first `FOR UPDATE ... SKIP LOCKED`, stores
  attempt counts/backoff and five-minute crash-recovery leases, and uses a pinned
  connection advisory lock to serialize each session across checkpoint commits.
- Backend cleanup commits in batches of at most 20 questions, preserves media
  keys after failed deletion, handles rollback after file removal, and checkpoints
  backend progress separately from verified visual cleanup. It never deletes a
  session row or relies on cascading deletion of Member 2 data.
- New uploaded and synthesized audio uses private session-prefixed UUID keys,
  fitting the existing 128-character DB fields. Existing random UUID keys remain
  readable. No key or filesystem path is returned publicly.
- Synthesized-audio writes hold the same session row lock as deletion. A crash
  before key persistence leaves a session-attributable file. Scoped orphans are
  removed during explicit deletion, without touching other sessions. A lost
  COMMIT acknowledgement does not cause immediate unlinking of a possibly
  published answer.
- The existing reference-aware orphan sweep handles both key formats. Legacy
  unreferenced random keys cannot be attributed to a session; backend completion
  stays pending until the existing sweep removes them. No new retention/grace
  default was invented. Legacy-file attribution checks stream the private root
  with constant memory; filesystem scan time still scales with root size.
- Retrieval, VLM-client and TTS work executes in cancellable spawned processes.
  Cancellation waits for confirmed exit; a parent watchdog handles abrupt parent
  death. A local session registry provides trusted cancellation acknowledgement.
- Actual computation also holds a shared PostgreSQL session-work lock in the
  child, with authorization rechecked after acquisition. STT uses the same fence.
  Deletion requires the exclusive lock before backend cleanup. A late-starting
  child cannot process a session deleted while it was starting, and a live child
  cannot be mistaken for an exited parent.
- STT polls authorization, cancels a blocked audio-delivery thread by terminating
  its child, confirms exit, and clears the last request payload while idle.
- Locked session queries refresh SQLAlchemy state so stale `active` objects do
  not bypass committed stop/deletion. Windows/POSIX coordinator locks and abrupt
  process-exit recovery are verified.

No new age-based Q&A purge or public completion field was implemented without
policy/contract approval. Those are explicit gates below, not claimed completion.

## Authorization audit

All resource routes use the existing bearer access-token model: signed HS256,
required `sub`, `iat`, `exp`, `purpose=access`, and an existing authenticated user.
Missing, invalid, expired and wrong-purpose credentials return 401. Other-owner
resources are hidden with 404. Existing health, login and non-secret pairing
configuration remain intentionally public. Legacy public worker-control routers
remain unmounted.

| Mounted `/api/v1` route | Authorization and deletion behavior |
| --- | --- |
| POST `/sessions` | Authenticated owner creates backend UUID; scoped camera token and trusted worker dispatch |
| GET `/sessions/current` | Owner-only created/active lookup; atomic deletion leaves joinable states |
| GET `/sessions/{id}` | Owner predicate; deletion tombstone blocks room metadata |
| GET `/sessions/{id}/status` | Owner-only observation; canonical lifecycle retained; completion field awaits approval |
| POST `/sessions/{id}/stop` | Owner/session lock, original stop timestamp and cleanup checkpoints preserved |
| POST `/sessions/{id}/viewer-token` | Owner, joinable state, no stop/deletion; one room, subscribe only, expiry |
| POST `/sessions/{id}/camera-token` | Owner, joinable state, no stop/deletion; camera source only, expiry |
| DELETE `/sessions/{id}` | Owner/session lock; 503 without enablement/schema; 202 only after durable commit |
| POST `/questions/audio` | Owner/session lock; tombstone checked before idempotency replay; bounded WAV validation |
| GET `/questions?session_id=...` | Owner/session and cursor scope; revocation checks before/after assembly |
| GET `/questions/{id}` | Question owner plus owning session; tombstone denies data |
| GET `/questions/{id}/audio` | Owner/session, completed/unexpired media; recheck before returning bytes |
| GET `/frames?session_id=...` | Owner/session and scoped cursor; revocation checks around repository reads |
| GET `/frames/{id}` | Frame-to-session owner join; revocation checks around metadata reads |
| GET `/frames/{id}/image` | Same owner join and revocation checks; M2 image lookup, bounded validated JPEG |

Normal API responses, including errors and tokens, carry `private, no-store`,
`nosniff` and `Vary: Authorization`, preserving CORS `Origin`. Private audio reads
validate internal keys and regular files; Unix also uses `O_NOFOLLOW` and
`O_NONBLOCK`. Windows retains pre-open symlink checks. The private root must be
owned by the service account. No unrestricted static mount or arbitrary path API
was added. Already delivered bytes cannot be recalled.

## Deletion architecture and crash outcomes

Canonical session states remain `created`, `active`, `stopping`, `stopped`,
`failed`. Deletion is separate durable intent, not an overloaded stop timestamp.
The proposed journal contains session ID, requested time, backend/visual/completed
checkpoints, next retry, attempt count and paired lease fields. It retains the
session/tombstone instead of cascading through visual records.

Acceptance locks the owner session, inserts intent with conflict-safe semantics,
records stop, cancels pending questions and clears leases, then commits before
202. Repeat requests preserve the original timestamp/checkpoints. Journal reads
include completed tombstones. Process-local flags are never the source of truth.

The retry sequence is trusted vision/room stop, local process cancellation,
exclusive cross-process backend-work fence, backend media/Q&A cleanup and commit,
then Member 2 visual cleanup through the documented adapter only. Missing/False/
failed visual acknowledgement remains pending. Completion is persisted only
with both backend and visual checkpoints; PostgreSQL rejects a completed timestamp
without both. A crash after external success repeats the idempotent handoff.

A process dying after claiming work leaves a durable lease, reclaimed after
expiry. A lost acceptance COMMIT acknowledgement leaves either the entire intent
and stop committed or neither. Partial filesystem deletion leaves DB keys for
retry. A rolled-back DB cleanup can safely delete already-missing media again.
An interrupted new audio write remains attributable by its private session key.
A failed worker stop, active computation lock or unknown legacy orphan prevents
backend completion. Pending work remains revoked throughout.

Inherited stop coordination can infer its vision-worker checkpoint after losing
its child handle and deleting the room. That alone is not proof of M2 producer
quiescence; M2's verified visual acknowledgement must fence producers independently.
Neither a deletion count nor an empty frames query proves filesystem cleanup.

## B. Required decisions and exact unapplied patches

See [the approval proposal](m3-w4-t1-approval-proposal.md) and
[the exact shared patch](m3-w4-t1-proposed-shared.patch). The patch passes
`git apply --check` and has not been applied.

1. **Members 2/3 schema review:** approve revision `50deletion01` after
   `1dadda72c1a0`, its shared-Base mapping and metadata registration. The adjacent
   proposed SQL is identical upgrade DDL. Downgrade refuses a populated journal
   to avoid revocation loss. No visual model/FK is changed.
2. **Members 1/2/3 API review:** approve optional `deletion_status` on the existing
   owner-only `/sessions/{id}/status`, values null/pending/completed, and confirm
   repeated DELETE remains 202 with the existing pending acceptance body. No new
   endpoint is proposed. The existing contract defines only pending, so the
   public response is deliberately unchanged until approval. Internal progress
   is implemented and tested, but is not a client-visible completion API.
3. **Team retention policy:** choose durations/anchors for uploaded WAV,
   synthesized WAV, Q&A records and tombstones; confirm explicit deletion removes
   Q&A regardless of ordinary retention. Approve visual expiry/availability with
   M2 as well. No approved numerical Q&A/visual policy exists in current contracts.

Inherited settings remain `QUESTION_AUDIO_RETENTION_SECONDS` (code default 3600,
range 60–3600) and `QUESTION_ANSWER_AUDIO_RETENTION_SECONDS` (default 86400, range
60–604800). Existing configurable expiry and maintenance behavior is tested.
An older audio report says 900 seconds; neither document constitutes final team
approval. The existing orphan sweep uses its inherited 3960-second grace. The
existing retrieval adapter's 24-hour evidence-validity fallback is also not an
authoritative M2 expiry signal or approved visual retention policy. It must be
replaced by approved availability metadata at integration, not mistaken for a
working age-based visual purge. No new retention defaults were introduced here.

The contract defines consented identifiable test subjects, not a consent request
field/version/schema. No consent API was invented. All tests use synthetic data.

## C. External integration and practical limits

**Member 2 / #26:** supply/approve the existing narrow
`VisualDeletion.delete_session(session_id)` handoff. True must verify stopped
producers, invalidated buffers/retrieval, original/derived files, records,
embeddings/events and orphan reconciliation. Existing `delete_frame` and
`delete_session_frames` primitives commit DB deletion before file removal and
return a count; they cannot establish this acknowledgement. No alternate visual
cleanup is implemented. Also supply approved expiry/availability metadata.

**Member 1 / #13:** approve the existing status-route addition and frontend
origins; verify pending/completed handling, revoked history/audio invalidation,
bearer media loading and actual camera/viewer shutdown. Existing LiveKit JWTs
may replay until expiry after room deletion; stopping backend issuance is not
immediate LiveKit JWT revocation. No client/infrastructure acceptance is claimed.

**Model service:** terminating the backend VLM HTTP client does not prove that a
separate model server stops GPU inference immediately. No approved remote-cancel
RPC exists here. Backend computation and persistence are fenced and its local
processes terminate; remote-service behavior and real model/device performance
remain integration checks. Spawned stages reload local model resources, so
latency and memory must be measured on the demonstration hardware.

Set `CORS_ALLOWED_ORIGINS` to an approved JSON list of exact HTTP(S) origins.
Default is empty. Wildcards, credentials, paths, queries and fragments are
rejected; cookies are disabled. No deployment origin was guessed.

## D. Remaining Member 3 implementation defects

No failing independently actionable Member 3 defect was found in the final
Windows/Ubuntu suites. This is not real-model or cross-member acceptance.
Production activation, public completion reporting and age-based Q&A/visual
retention remain blocked by the precise decisions in B; they are not represented
as working production features. Applying approved metadata/migration and the
agreed public response change is subsequent Member 3 integration work. No shared
file was changed to bypass those decisions.

## E. Actual verification and file scope

Runtime: Python 3.11.18, Ubuntu WSL PostgreSQL 16.15 with pgvector. The runner
creates a uniquely named `visionassist_task50_test_<uuid>` database, installs
only prerequisites and existing migrations, executes tests and drops only that
generated database in `finally`. The application database's tables/data are not
modified. Proposed DDL tests require that disposable-name prefix and remove
their journal table. Temporary synthetic media is used throughout.

Commands invoked (UbuntuPython denotes the existing Ubuntu Python 3.11 runtime;
its private absolute location is omitted):

```powershell
wsl -d Ubuntu -u root -- $UbuntuPython backend/tests/run_isolated_postgres.py
.\.venv\Scripts\python.exe -m pytest backend/tests -q --disable-warnings --tb=short
git apply --check docs/testing/m3-w4-t1-proposed-shared.patch
git diff --check
```

The runner executes `alembic -c database/alembic.ini heads`, `upgrade head`,
`check`, the 4 original focused security/deletion files, the new durable-provider
and process-cancellation files, and full `pytest backend/tests`.

| Final check | Actual result |
| --- | --- |
| Ubuntu original focused security/deletion/recovery files | 109 passed, 0 failed, 0 skipped, 1 warning; 6.74s |
| Ubuntu concrete durable provider/scheduler + process cancellation | 24 passed, 0 failed, 0 skipped, 1 warning; 17.22s |
| Ubuntu full backend suite | 665 passed, 0 failed, 4 skipped, 1 warning; 88.93s |
| Windows full backend suite | 360 passed, 0 failed, 309 skipped, 1 warning; 65.18s; exit 0 |
| Existing Alembic upgrade | Passed; one head `1dadda72c1a0` |
| Existing Alembic drift check | Failed only on pre-existing M2 HNSW index drift; runner exit 1 |
| Proposed shared patch `git apply --check` | Passed; not applied |
| `git diff --check` | Passed |

The concrete provider, real committed requests, abandoned leases, subprocess
restart, schema/completion constraints, bounded scheduler, actual lifespan,
partial media/DB failure, concurrent claims, child locks and stop during all four
processing stages are tested against PostgreSQL. External vision, room and visual
acknowledgements in deletion tests are fakes. Model-free processes test actual
termination; real STT/checkpoints and actual vision/LiveKit integration remain
opt-in skips. The earlier TEMP journal tests are retained as boundary tests and
are not labeled production durability.

Existing migrations upgrade cleanly with one head `1dadda72c1a0`. Alembic `check`
still fails on the pre-existing M2 `ix_visual_frames_embedding_hnsw` metadata
drift. No M2 migration/model was edited. The runner intentionally returns nonzero
for that drift even when all pytest suites pass. Windows pytest also emits a
pre-existing temporary-directory atexit PermissionError after its successful
exit; no external directory was deleted or permission-modified to hide it.

Changed files are confined to `backend/app/`, `backend/tests/` and these Task #50
documents. Runtime additions: `services/{deletion_store,deletion_retry,
backend_work,cancellable_process,session_deletion}.py`, `core/http_security.py`.
Existing route guards, config/lifespan, private audio/orphan/ingestion services,
question job/recovery/credential/dispatch locks, coordinator and speech controls,
and AI retrieval/answer/pipeline modules were updated. Tests include the isolated
runner and `test_{authorization_hardening,session_deletion,session_deletion_unit,
session_claim_recovery,durable_deletion,cancellable_operations}.py`. Documentation
includes this report, the approval proposal, proposed SQL and unapplied patch.
No `.env`, teammate code, shared migration/contract, develop or main edit; no
commit, push, merge or PR.

### Exact changed files (38)

- `backend/app/ai/local_answer_pipeline.py`
- `backend/app/ai/m2_retrieval_adapter.py`
- `backend/app/ai/question_pipeline.py`
- `backend/app/ai/retrieval_jobs.py`
- `backend/app/ai/retrieval_queue.py`
- `backend/app/api/auth.py`
- `backend/app/api/frames.py`
- `backend/app/api/question_history.py`
- `backend/app/api/questions.py`
- `backend/app/api/sessions.py`
- `backend/app/core/config.py`
- `backend/app/core/http_security.py`
- `backend/app/main.py`
- `backend/app/services/audio_orphans.py`
- `backend/app/services/audio_storage.py`
- `backend/app/services/backend_work.py`
- `backend/app/services/cancellable_process.py`
- `backend/app/services/deletion_retry.py`
- `backend/app/services/deletion_store.py`
- `backend/app/services/question_ingestion.py`
- `backend/app/services/question_jobs.py`
- `backend/app/services/question_recovery.py`
- `backend/app/services/session_credentials.py`
- `backend/app/services/session_deletion.py`
- `backend/app/services/session_dispatch.py`
- `backend/app/services/worker_coordinator.py`
- `backend/app/speech/process.py`
- `backend/tests/run_isolated_postgres.py`
- `backend/tests/test_authorization_hardening.py`
- `backend/tests/test_cancellable_operations.py`
- `backend/tests/test_durable_deletion.py`
- `backend/tests/test_session_claim_recovery.py`
- `backend/tests/test_session_deletion.py`
- `backend/tests/test_session_deletion_unit.py`
- `docs/testing/m3-w4-t1-approval-proposal.md`
- `docs/testing/m3-w4-t1-proposed-deletion-schema.sql`
- `docs/testing/m3-w4-t1-proposed-shared.patch`
- `docs/testing/m3-w4-t1-security-deletion.md`
