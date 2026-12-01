# Task #50: exact coordination decisions, not applied changes

Production schema and public contracts are unchanged. The following is review
material only; no migration or shared metadata file was edited. Backend provider
and scheduler are implemented against this proposal and tested in a disposable
database with real transactions and process restarts. This tests the proposed
design, not acceptance of an approved/deployed schema.

## Send-ready approval request to the team owner

> Task #50 needs three recorded decisions before production activation.
>
> **Schema:** approve the [exact unapplied patch](m3-w4-t1-proposed-shared.patch):
> revision `50deletion01` after `1dadda72c1a0`, the shared-Base mapping and metadata
> import. It adds durable intent, retry leases and separate backend/visual
> checkpoints; it retains the session/tombstone and changes no visual FK.
> API §12 mandatory rules 1/4/5/6 and Database §2 require one reviewed migration
> chain and clean-database verification [C1].
>
> **Status:** approve optional `deletion_status: null | pending | completed` on
> the existing owner-only session status response. Confirm repeated DELETE,
> including after completion, returns 202 with the existing pending acceptance
> body; clients use status polling for completion. API §4.5 defines 202/pending
> and requires asynchronous completion tracking, but §4.4 does not yet define a
> deletion completion field. Cross-member review is required by §17.6 [C2/C3].
>
> **Retention:** record numerical durations and expiry anchors for input WAV,
> synthesized WAV, Q&A, tombstones and visual availability; confirm whether
> explicit deletion overrides ordinary retention and removes backend Q&A.
> Confirm the temporary proposal to preserve tombstones until an approved purge
> policy exists. Existing 3600s/86400s settings and the 3960s orphan grace are
> inherited behavior, not approval. API §13 requires an approved, documented
> configurable policy; Integration Decisions §D.5–6 defers Q&A policy [C4].
>
> Please name M2's verified visual-cleanup adapter/acknowledgement and M1's
> status/client owner. Database §9 and Integration Decisions §D.2/4 prohibit
> claiming completion while files or evidence integrity remain unresolved [C5].
> M3 will implement the approved status/policy decisions, integrate the approved
> migration and run the post-approval checklist. Current DELETE remains 503;
> Task #50 is not fully accepted. Evidence so far: Ubuntu 665 passed/4 skipped,
> Windows 360 passed/309 skipped; real PostgreSQL proposed-schema tests passed,
> while external visual/room acknowledgements were fakes.

## Exact contract authority

These citations refer to the current repository at base `25340a3`; proposed
decisions above are explicitly distinguished from existing clauses.

| Ref | Existing clause and repository location | Consequence / proposed change |
| --- | --- | --- |
| C1 | [API §12, mandatory migration rules](../contracts/API_CONTRACT.md#mandatory-migration-rules), lines 735–743, especially rules 1, 4, 5, 6; [Database §2](../contracts/DATABASE_CONTRACT.md#2-migration-infrastructure), lines 22–32 | One chain, no conflicting heads, M2/M3 schema review, clean PostgreSQL tests. Add the proposed journal revision/mapping only after recorded approval. |
| C2 | [API §4.5](../contracts/API_CONTRACT.md#45-delete-session-data), lines 310–338 | Specifies 202 with `deletion_status=pending`, M3 authorization/M2 visual ownership, safe repeats and completion tracking. Exact clause: “The client must not treat `pending` as completed deletion.” The repeated-after-completion interpretation still needs confirmation. |
| C3 | [API §4.4](../contracts/API_CONTRACT.md#44-get-session-status), lines 265–308; [§4.1](../contracts/API_CONTRACT.md#41-session-states), lines 186–198; [§17](../contracts/API_CONTRACT.md#17-contract-change-control), lines 850–864, items 4–7 | No existing completion field or deleting/deleted lifecycle enum. Proposed optional field extends the existing response; update its examples, dependent tests and OpenAPI only after cross-member review. |
| C4 | [API §13](../contracts/API_CONTRACT.md#13-multimedia-retention-privacy-and-deletion), lines 747–758; [Integration Decisions §D](../architecture/INTEGRATION_DECISIONS.md), lines 38–49, items 5–6 | Requires configurable retention and approved/documented final policy; Q&A retention remains separately defined. Choose explicit durations/anchors and deletion override, not new inferred defaults. |
| C5 | [Database §9](../contracts/DATABASE_CONTRACT.md#9-deletion-and-retention), lines 194–213; [Integration Decisions §D](../architecture/INTEGRATION_DECISIONS.md), lines 38–49, items 2, 4, 6 | M3 coordinates Q&A, M2 owns visual deletion, partial filesystem/DB failures must reconcile, evidence associations must not dangle, access is denied while pending. Missing visual acknowledgement cannot become completed. |
| C6 | [Code Ownership §11](../architecture/CODE_OWNERSHIP.md#11-shared-file-ownership), lines 232–246; [§6](../architecture/CODE_OWNERSHIP.md#6-shared-database-rules), lines 135–165; API §17.6 | Shared contracts/migrations/configuration require coordination. M3 prepares this handoff; no unilateral shared or teammate-file edit is authorized. |

The contract's reviewed-PR process is future team coordination, not authorization
to open a PR or merge in this handoff. No message has been sent to the team owner.

## Approval 1: durable deletion journal

Requested decision from Members 2 and 3: approve
`m3-w4-t1-proposed-shared.patch` as one revision `50deletion01` following the
existing single head `1dadda72c1a0`. This is a complete, unapplied Git patch:

- `database/migrations/versions/50deletion01_session_deletions.py`: exact upgrade
  SQL and downgrade refusal when tombstones exist.
- `backend/app/models/session_deletion.py`: exact shared-Base mapping, defaults,
  constraints and partial index matching the proposed SQL.
- `database/models.py`: register that mapping in the existing Alembic metadata.

`git apply --check docs/testing/m3-w4-t1-proposed-shared.patch` validates the patch
against this checkout without editing any of those files. The adjacent
`m3-w4-t1-proposed-deletion-schema.sql` is the same upgrade DDL for isolated test
fixtures. No placeholder code needs to be filled in. The patch changes no visual
table or FK and encodes no guessed retention duration.

The migration must preserve session tombstones indefinitely until a separate
reviewed policy authorizes their removal. Session rows are retained; deleting
them must not implicitly remove Member 2's records/files. Downgrade/reversion
must not resurrect access to a deletion request. Disable new acceptance using
`SESSION_DELETION_ENABLED=false`; reads still consult installed tombstones.

After approval: integrate the mapping and revision in the existing chain, run
clean upgrade/downgrade/re-upgrade checks (empty journal), verify downgrade refusal
with a populated journal, then enable `SESSION_DELETION_ENABLED=true`. Enabling
without the table returns 503; startup never creates tables. No schema approval
has been inferred from having a writable backend directory.

## Approval 2: completion on the existing status route

Requested decision from Members 1/2/3: add this optional field to the existing
`GET /api/v1/sessions/{id}/status` representation (no new endpoint):

```diff
 {
   "session_id": "<uuid>",
   "status": "stopped",
+  "deletion_status": "pending",
   "stream": { "state": "stopped", "camera_publishing": false },
   "vision_worker": { "state": "stopped" },
   "ai_service": { "state": "unavailable" }
 }
```

Proposed values: null when no deletion requested, `pending` until **both** backend
and verified Member 2 cleanup are acknowledged, `completed` after their persisted
checkpoints. No lifecycle enum changes. Repeated DELETE remains HTTP 202 with
the existing `pending` acceptance body, including already completed requests;
the existing owner-only status route is the source of completion. Approval must
explicitly confirm this repeated-request interpretation. Until approved, the
public response stays unchanged and internal progress is not exposed through
headers, another endpoint or an invented response object.

## Approval 3: retention choices

Requested decision from all owners: specify the numerical durations and anchors
for (1) uploaded question WAV from upload time, (2) synthesized WAV from completed
synthesis, (3) question/transcript/answer records from question creation or session
termination, and (4) deletion tombstones. Also confirm explicit session deletion
overrides retention and removes backend Q&A. Current inherited settings are not
team approval: input WAV defaults to 3600s (an older report says 900s), synthesized
WAV defaults to 86400s; permitted existing ranges are 60–3600s and 60–604800s.
No approved Q&A age-retention policy exists. Do not choose a duration silently.
No automatic age-based Q&A/visual purge is added pending this decision.

## Member 2 / #26 handoff

Approve/supply the documented private `VisualDeletion.delete_session(session_id)`
adapter. True must acknowledge producer fencing, buffer invalidation, all original
and derived images, visual records/embeddings/events and orphan reconciliation.
The existing deletion-count primitives cannot establish this. External calls must
be bounded and idempotent; a crash after external success but before backend commit
must allow a verified repeated acknowledgement. No such real adapter is installed.

## Member 1 / #13 and model-service acceptance

Approve frontend origins and the above status shape; verify client invalidation
and old LiveKit credential replay/expiry on actual devices. A backend cancellation
now kills its spawned retrieval/VLM-client/TTS process and confirms exit. Closing
the HTTP client does not prove the separate model server immediately stops GPU
inference; no approved model-server cancellation RPC exists in these contracts.
This external limit must not be presented as an uncanceled backend worker.

## Activation, verification and ownership handoff

**Why production remains 503:** the concrete provider checks the enablement flag
and journal shape before mutation; the flag defaults false and the approved
migration chain does not install the proposed table. There is no startup DDL.
After the approved migration/mapping and status/policy implementation, M3 must
enable the flag and restart to activate cached settings and the recovery loop.
An owner request then commits intent, stop and cancellation atomically before
202. The scheduler resumes persisted work and records both required checkpoints.
Without verified M2 acknowledgement it remains pending, even though durable
acceptance is mechanically possible. No claim of full acceptance follows from
merely making 202 possible.

`SESSION_DELETION_ENABLED=false` preserves installed tombstone reads, but also
leaves the lifespan retry loop disabled after restart. Plan explicit retry
resumption; never discard a populated journal as an operational rollback.

The reproducible [post-approval checklist](m3-w4-t1-security-deletion.md#post-approval-implementation-and-verification-checklist)
covers clean upgrade/downgrade/re-upgrade, populated downgrade refusal, metadata,
PostgreSQL crash/retry/concurrency, all private-route authorization and in-flight
cancellation, real visual-file/FK failures, approved status and retention, full
suites and rollout. It includes the exact future migration command sequence and
isolated-database guard.

**Test adaptation required after migration:** current durable tests create/drop
the proposed journal inside disposable fixtures. M3 must change them to use the
migrated table and isolate their synthetic rows, while keeping missing/damaged
schema cases in separate disposable fixtures. The unapplied revision and ORM
mapping have not been executed as an Alembic migration; `git apply --check` is
only patch applicability validation. Current real DB evidence applies to the
proposal's DDL and the concrete provider/scheduler.

Recorded implementation-run evidence (not rerun for this documentation-only
handoff): Ubuntu **665 passed, 4 skipped**, Windows **360 passed, 309 skipped**;
focused runs **109 passed** and **24 passed**. Each suite reported one warning
and no test failures. Existing migrations upgrade with one head; Alembic `check`
still fails solely on existing M2 HNSW drift. Windows has a documented pre-existing
pytest temporary-directory atexit cleanup error after exit 0. Real model/device
tests remain opt-in and external acknowledgements were fakes. The report retains
the complete verified functionality, commands, durations and changed-file manifest.

Ownership is explicit: **M3** integrates the approved migration/status/policy,
adapts tests, configures recovery and wires the approved adapter; **M2** provides
verified visual cleanup and authoritative availability/expiry metadata and owns
the HNSW drift resolution; **M1** implements approved frontend polling, pending/
503 handling, media invalidation and streaming/token acceptance. The report's
[remaining-actions table](m3-w4-t1-security-deletion.md#remaining-actions-by-owner)
gives each action and the evidence required. This handoff changes no runtime,
shared schema/contract or teammate file and does not accept Task #50.
