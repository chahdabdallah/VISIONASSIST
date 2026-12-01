# Sprint 4 — Member 2 implementation status

## Implemented in code

- Frame retention is driven by the existing configurable `VISION_RETENTION_HOURS`
  policy (default remains 24 hours) and server-side UTC `created_at`, not a
  phone-supplied timestamp. Only completed/failed frames from stopped/failed
  sessions are eligible, so active sessions and in-flight processing are
  protected. `VISION_RETENTION_BATCH_SIZE` bounds each query.
- `FrameRetentionService` supports session-scoped runs, bounded keyset pages,
  dry-run by default, explicit apply, per-frame failure reporting, and repeat
  runs. It does not emit image paths, OCR, object labels, or media bytes.
- `python -m vision.scripts.maintain_multimedia` produces a read-only integrity
  and retention preview by default. Deletion requires explicit
  `--confirm-delete` plus `--apply-retention` and/or `--repair-orphans`.
  Orphan repair only removes unreferenced UUID JPEGs older than a 10-minute
  grace period and rechecks database references before unlinking.
- `inspect_integrity` reports frame/OCR/object/event counts, missing and orphan
  image references, invalid filenames, stale pending/processing frames, expired
  frames, and total private storage bytes. It streams metadata in bounded pages
  and never decodes image contents. The session filter scopes database records;
  orphan file attribution is intentionally omitted in session-scoped mode.
- Enhancement now returns an internal metadata result (applied/method/luminance
  diagnostics), keeps the existing image-only interface, uses BGR uint8 input,
  luminance-only LAB CLAHE for dim/flat scenes, and returns the original frame
  for already clear scenes. The persisted evidence remains the redacted source
  frame; the derivative is only used for analysis.
- Worker health includes last selection, redaction, persistence, OCR, and
  detector durations plus enhancement metadata. Processing remains a bounded
  queue with one consumer and reused model services; slow inference runs outside
  the LiveKit receive callback. No duplicate model pass was added, to avoid
  increasing interactive latency.
- `evaluate_multimedia_quality.py` scores versioned labeled JSONL data and
  reports selection P/R and important misses, OCR CER/WER/exact matches,
  detection label P/R/F1 and box mAP50 when annotations are supplied, retrieval
  P@K/R@K/MRR/empty-query correctness, embedding dimension/finiteness/similarity,
  and stage latency median/p95 grouped by condition.

## Operational behavior and boundaries

Image deletion runs while the session-scoped row still proves the relationship;
the filesystem object is unlinked before the metadata transaction commits. If
the commit fails, integrity reports the retained row with a missing image and a
retry is safe. Metadata deletion uses shared PostgreSQL foreign-key cascades for OCR,
objects, and embedding-bearing frame rows; processing-event foreign keys are
set null by the established schema. A failed unlink leaves metadata intact for
retry. External session/Q&A authorization
and evidence-reference semantics remain Member 3's contract and are not changed
here.

The utility is explicit rather than a background scheduler: the project has no
approved retention deployment schedule yet. Team policy for the existing
24-hour default must be confirmed with the shared-data owner before enabling
automatic periodic deletion in a live deployment.

## Sprint 4 evaluation still requiring measured data

The evaluation tool and schema are ready, but they do not manufacture accuracy
claims. Existing Sprint 2 reports contain a 50-candidate synthetic frame
selection benchmark, two OCR fixture examples, and earlier live pipeline counts.
The required broader held-out labeled set, category/condition metrics, object
box labels, latency runs on the demonstration laptop, real-session cleanup and
recovery evidence must be populated and reviewed before claiming empirical
acceptance. See `m2-w4-evaluation-format.json` and the existing reports under
`docs/testing/`.
