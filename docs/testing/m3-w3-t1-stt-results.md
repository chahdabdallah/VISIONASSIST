# Task 47: English/French speech-to-text

## Implementation

Existing multipart upload and question-status contracts are unchanged.
A separate sequential worker claims persisted queued questions.
It commits the claim before inference, revalidates private PCM WAV input,
checks its SHA-256, and uses a reusable faster-whisper child process.
A valid leased result persists transcript and internal diagnostics before
advancing to retrieving. No answer or visual evidence is fabricated.

CPU inference uses four threads by default and one job at a time.
A PostgreSQL advisory lock prevents a second cooperating worker for the
same database. This does not coordinate unrelated AI applications.

Inference waiting is limited to 90 seconds. Timeout/cancellation discards
the child. Database/storage waits and process termination add overhead;
this is not a strict end-to-end wall-clock guarantee.
Stopped sessions reject late results.
Expired leases are reconciled as interrupted failures, not silently replayed.
Repeated client_request_id does not create another question or attempt.

## Pinned configuration

- faster-whisper 1.1.1
- CTranslate2 4.8.4
- Systran/faster-whisper-small
- Revision: 536b0662742c02347bc0e980a01041f333bce120
- model.bin SHA-256:
  3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671
- CPU INT8, beam size 5, temperature 0.
- Explicit en/fr; VAD enabled; previous-text conditioning disabled.

model.bin is checked before model loading.
Supporting checkpoint files must come from the same pinned revision.
Existing model licensing/attribution references:
backend/app/ai/model_manifest.md and backend/app/ai/ATTRIBUTION.md.
No weights or raw recordings are committed.

## Observed verification: 2026-11-03

- Ordinary backend suite: 403 passed, 2 skipped, one deprecation warning,
  77.64 seconds.
- The skipped opt-in real-model API tests passed separately:
  English and French, 2 passed, 16.65 seconds.
- Real API upload, child-process inference, persisted transcript, polling,
  and matching upload retry were verified with FastAPI TestClient.
- This is not proof of M1 phone-client or real HTTP deployment acceptance.
- Empty-schema upgrade/check/downgrade/re-upgrade/check passed.
- Temporary verification schema removed.
- git diff --check passed.

Existing regression recordings:
- English inference including load: 6.469 seconds.
- French inference with reused model: 2.828 seconds.
- Both matched tester-confirmed references: WER 0%, CER 0%.
- Digital silence rejected for en and fr before inference.
These recordings were previously used during development.

## New recording evaluation

Four additional recordings were evaluated without reference prompts.
French recordings were supplied by the tester's friend.
References were confirmed by the tester; initial French references were
corrected because the original sentences were recorded, not replacements.
Audio and model outputs were unchanged during rescoring.

Normalization: Unicode NFC, case folding, punctuation replaced with spaces,
whitespace collapsed. Accents remain significant.
WER uses word tokens. CER excludes whitespace.
Rates are edit counts divided by reference length.

| Case | Duration | STT time | WER | CER |
|---|---:|---:|---:|---:|
| EN short | 4.075 s | 5.250 s including load | 0% | 0% |
| EN longer | 8.171 s | 2.563 s | 0% | 0% |
| FR short | 5.908 s | 2.265 s | 57.14% | 33.33% |
| FR longer | 11.967 s | 2.750 s | 23.81% | 10.98% |

Language totals:
- English: 0/25 word errors; WER 0%, CER 0%.
- French: 9/28 word errors; WER 32.14%, CER 16.04%.

French recognition quality remains a material limitation.
Confidence proxies are not calibrated correctness probabilities.
The small scripted set does not establish general bilingual accuracy,
broad accent coverage, or performance on recordings near the 30-second limit.
The tester confirmed no deliberate background noise in the four recordings.
Speaker permission/retention scope should be recorded before sharing media.
Raw recordings and detailed evaluation outputs remain outside Git.
The local M4A conversion helper does not add M4A upload support.

## Reproducible checks

From repository root, with the dedicated test database configured:
- python -m pytest backend/tests -q -x --tb=short
- python -m backend.scripts.check_question_migrations

Real tests require the speech environment, private samples and
RUN_REAL_STT=1:
- python -m pytest backend/tests/test_transcription_real_api.py -v

Evaluation helpers:
- python -m backend.scripts.check_real_transcription --model-dir MODEL_DIR --samples-dir SAMPLE_DIR
- python -m backend.scripts.evaluate_stt_samples
- python -m backend.scripts.score_stt_regression

## Runtime

Install backend/requirements-speech.txt in the separate speech environment.
Apply the shared Alembic migrations before starting the worker.
Keep DATABASE_URL and credentials private.
Run from repository root using the speech environment's Python:

python -m backend.app.speech.worker --model-dir PRIVATE_MODEL_DIR

STT_MODEL_DIRECTORY can alternatively supply the local model directory.
The worker and API must use the same database and private audio directory.
Run only one speech worker per database.
Stop the worker before replacing checkpoint files.
STT does not load when importing or starting the public FastAPI application.

## M1 and Task 48 handoff

M1: keep the agreed WAV multipart upload and authenticated polling.
Verify an actual phone recording becomes a persisted transcript.
Display pending/failed states and allow a new recording after failure.
Do not treat transcription as a completed answer.

Task 48: consume the genuine transcript and language at retrieving.
The current lease belongs to the speech worker and expires normally.
A deliberate next-stage lease handoff is still required; do not let work
silently stall or claim that retrieval/generation is already integrated.
Until Task 48 is connected, retrieving can later reconcile as interrupted.
No placeholder answer is generated.

Remaining acceptance:
- M1 real-client verification.
- Confirmed noise-condition coverage and broader speech-quality evaluation.
- Task 48 next-stage coordination.
- PR review and merge into develop.
Issue: #47. Feature branch targets develop.


## Synthetic-noise stress test

Seeded Gaussian noise was added to the two longer recordings.
Target SNR: 10 dB over the full recording. Seed: 47.
No clipping was observed. No reference text was supplied to Whisper.

| Sample | WER | CER | STT time |
|---|---:|---:|---:|
| English | 11.11% | 5.00% | 5.718 s including load |
| French | 28.57% | 15.85% | 2.468 s with reused model |

These are augmented versions of existing samples, not independent held-out
recordings. This does not establish performance with real environmental noise.
Real room-noise speech verification remains pending.
Command: python -m backend.scripts.check_stt_noise


## Repetitive decoder-output rejection

A further French room-noise retry produced a long sequence of repeated
numbers from a 3.605-second recording. This was an invalid recognition
result, not a successful transcript.

The adapter now rejects eight or more consecutive identical word/number
tokens with STT_INVALID_RESULT. It does not fabricate replacement text.
This heuristic may also reject intentional repetition and does not detect
all hallucinations or establish general French accuracy.

Verification:
- Engine tests: 20 passed in 0.27 seconds.
- The same real recording was rerun and rejected with STT_INVALID_RESULT.
- Original unguarded results remain outside Git.
- Full regression after the guard is recorded separately.


## Final regression after repetition guard

406 passed, 2 opt-in real-model tests skipped, one dependency deprecation
warning, 76.23 seconds. The two real-model API tests passed separately before
the guard. The problematic real recording was verified rejected after it.
git diff --check passed.
