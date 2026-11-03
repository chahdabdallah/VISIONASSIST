# VISIONASSIST — Shared Database and Migration Contract

**Status:** Provisional implementation contract  
**Database:** PostgreSQL 16 + pgvector  
**ORM:** SQLAlchemy 2.x  
**Driver:** psycopg 3  
**Migrations:** Alembic  
**Owners:** Member 2 and Member 3

## 1. Database Architecture

VISIONASSIST uses one shared PostgreSQL database.

Member 2 owns multimedia-processing tables and their repositories.

Member 3 owns authentication, sessions, questions, answers and public API access.

Member 1 never accesses PostgreSQL directly.

Do not introduce duplicate tables, independent databases or conflicting ORM configurations.

## 2. Migration Infrastructure

- Exactly one Alembic configuration and migration history for the shared database.
- Member 3 initializes and maintains the shared Alembic environment.
- Member 2 creates revisions for approved multimedia schema changes.
- Both members use the same SQLAlchemy declarative registry/metadata.
- No duplicate migration revision IDs.
- No conflicting Alembic heads merged into `develop`.
- Shared migration changes must be tested on a clean PostgreSQL database.
- All migration files are committed to Git.

Canonical shared location:

```text
database/
    __init__.py
    base.py
    session.py
    alembic.ini
    migrations/
        env.py
        versions/
```

Member 3 creates this structure in Sprint 1.

Member 2 imports the approved shared database base and session configuration.

## 3. Table Ownership

### Member 3

- `users`
- `sessions`
- `questions`
- `answers`
- `question_evidence`

### Member 2

- `visual_frames`
- `frame_ocr`
- `frame_objects`
- `vision_processing_events`

Do not create independent versions of another member's tables.

## 4. Required Schema Relationships

```text
users
  |
  +--- sessions
          |
          +--- visual_frames
          |       |
          |       +--- frame_ocr
          |       +--- frame_objects
          |       +--- embedding data
          |
          +--- questions
                  |
                  +--- answers
                  |
                  +--- question_evidence
                           |
                           +--- visual_frames
```

Each visual frame belongs to one session.

Each OCR result belongs to one visual frame.

Each object detection belongs to one visual frame.

Each evidence-reference record must refer to a valid question and an existing visual frame, unless a deliberate deletion policy handles expired evidence through a non-dangling tombstone or equivalent.

## 5. Identifier and Time Conventions

- Primary identifiers: UUID.
- `session_id`: UUID foreign key.
- `frame_id`: UUID.
- `question_id`: UUID.
- Timestamps: timezone-aware UTC.
- SQL and Python naming: `snake_case`.
- Public serialization: ISO 8601 with UTC timezone indication.
- Never use local machine time as an unlabelled database timestamp.
- Preserve the distinction between `captured_at`, `received_at` and `processed_at`.

## 6. Required Migration Ordering

The logical migration dependency order is:

1. PostgreSQL pgvector extension and shared SQLAlchemy infrastructure.
2. Member 3's `users` and `sessions` tables.
3. Member 2's visual frame and metadata tables.
4. Member 3's question, answer and evidence-reference tables.
5. Member 2's embedding/index migrations.

Question and answer tables may be introduced earlier if their foreign-key dependencies are already satisfied. The evidence-reference table must not reference a frame table that does not yet exist.

All revisions must have valid `down_revision` dependencies.

Parallel feature branches must be rebased or reconciled before merging to avoid competing heads.

## 7. Multimedia Storage

Original selected frame images are stored in protected server-side storage, not in public frontend directories.

The database stores approved storage references and metadata.

Required visual-frame fields include:

- `frame_id`
- `session_id`
- `captured_at`
- `received_at`
- `processed_at`
- `image_path`
- `width`
- `height`
- `sharpness_score`
- `novelty_score`
- `information_score`
- `phash`
- `processing_status`
- `embedding`
- `created_at`

Additional metadata fields must be reviewed before implementation.

The embedding column is nullable for frames without appropriate searchable content.

Its vector dimension must match the approved embedding model.

### Sprint 1 embedding dimension decision

The current ORM and Alembic multimedia migration deliberately use
pgvector Vector() without a fixed dimension.

The embedding inference service is not yet implemented. Therefore,
384 dimensions is a candidate configuration, not an approved
database requirement.

Until a model is approved:
- Keep embeddings nullable.
- Retain the embedding_model identifier.
- Do not introduce a fixed-dimensional vector index.
- Do not persist embeddings of unknown model identity.

Before introducing production similarity search, Members 2 and 3
must agree on:
- Exact embedding model and version.
- Output vector dimension.
- Normalization and similarity metric.
- Dimension validation on writes.
- Index type and migration strategy.
- Handling of existing embeddings when models change.

This decision does not constitute teammate approval.

## 8. Processing and Evidence Integrity

- Every frame and metadata record must have valid ownership relationships.
- OCR and object records must use foreign keys to `visual_frames`.
- The backend must not expose raw image storage paths.
- Retry operations must not create duplicate persisted observations.
- The database must distinguish pending, processing, completed and failed frame states.
- The system must support frames with no OCR text or no detected objects.
- Retrieval must exclude deleted and invalid evidence.
- Evidence links must preserve the association between AI answers and actual observations.

## 9. Deletion and Retention

Member 3 authorizes session deletion and coordinates questions/answers.

Member 2 deletes corresponding visual records, embeddings and protected images.

Deletion must:

- Stop new processing for the deleted session.
- Clear session-specific temporary buffers.
- Remove or invalidate visual evidence links.
- Prevent deleted images from being retrieved.
- Apply the same retention policy to derived images.
- Handle repeated deletion idempotently.
- Detect orphaned files and incomplete cleanup.
- Avoid claiming success while filesystem cleanup remains incomplete.

The chosen baseline is removal of question-to-frame evidence associations when the referenced visual frame is deleted (tested `ON DELETE CASCADE` from `visual_frames` to `question_evidence`, or equivalent explicit cleanup). Questions and answers may remain only under the separately documented Q&A retention policy, without broken evidence references or access to deleted images. See `docs/architecture/INTEGRATION_DECISIONS.md` for the complete decision. The final foreign-key behavior must be reflected in the implemented migrations.

A PostgreSQL transaction alone cannot atomically delete external image files; the storage cleanup mechanism must explicitly handle partial failures.

## 10. Database Security

- No database credentials in Flutter or React.
- No database credentials committed to Git.
- Use `.env.example` for safe configuration samples.
- Use parameterized SQL through approved repositories.
- Apply session scope to visual retrieval queries.
- Perform user authorization in Member 3's backend.
- Do not expose filesystem paths through external APIs.
- Log processing errors without recording private images or OCR text unnecessarily.

## 11. Integration Verification

Before approving Sprint 1, verify:

- Shared database environment imports successfully.
- PostgreSQL connection succeeds.
- pgvector is available.
- Alembic has one head.
- `users` and `sessions` migrations apply.
- Multimedia schema migrations apply.
- A valid session can reference stored visual frames.
- Invalid session foreign keys are rejected.
- Clean database reconstruction succeeds.
- Member 2 and Member 3 use the same database configuration.

Before final release, additionally verify:

- OCR and object records persist correctly.
- Vector dimension matches the model.
- Question evidence references valid frames.
- Deleted data is excluded from retrieval.
- Session cleanup removes or invalidates associated evidence.
- No orphaned media remains after reconciliation.

## 12. Change Control

- Member 3 maintains shared database infrastructure.
- Member 2 owns multimedia schema changes.
- Shared migrations require review when modifying another member's tables or references.
- No unreviewed schema changes may be merged into `develop`.
- Every migration PR must document its dependencies and provide a clean-database test.
- Any agreed schema modification must be reflected in the shared API contract.

## 13. Definition of Done

- One PostgreSQL database.
- One shared SQLAlchemy metadata configuration.
- One coherent Alembic migration chain.
- Clearly separated ownership.
- Correct foreign-key dependencies.
- Compatible vector storage.
- Secure image references.
- Coordinated session deletion.
- Reproducible installation and migration tests.

This contract defines the intended database design. Implementation acceptance requires the corresponding code and migrations to pass integration tests.

### Sprint 1 LiveKit frame timestamp contract

The LiveKit subscriber currently creates FrameCandidate objects
with received_at = datetime.now(timezone.utc).

This timestamp represents when the vision worker processed the
decoded incoming frame. It is not an authoritative Android camera
capture timestamp.

The current FrameCandidate model does not expose captured_at.
SelectedFrame and persisted visual_frames records require captured_at.

Sprint 1 convention:
- All application timestamps must be timezone-aware UTC.
- received_at identifies worker-side reception/processing time.
- captured_at identifies camera capture time only when trustworthy
  capture metadata is actually available.
- Until that metadata is available, downstream code may use a
  worker-observed timestamp as a provisional ordering fallback.
- Such fallback timestamps must not be presented as verified
  camera capture times or used to claim exact camera-to-worker latency.
- The fallback's provenance must be retained or explicitly
  documented until the shared metadata model supports a source flag.
- The conversion from FrameCandidate to SelectedFrame must preserve
  this distinction; it is not yet validated end-to-end.

Member 1 and Member 3 must approve the final capture timestamp
source, transport format and fallback representation before
real Android integration acceptance.
