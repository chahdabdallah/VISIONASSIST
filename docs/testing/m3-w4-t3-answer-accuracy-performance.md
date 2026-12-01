> **Integration note:** The pilot figures below are Member 3's recorded branch
> evidence, not a new benchmark on this checkout. The evaluation tools, registry,
> scoring sheets, and regression checks are integrated; the held-out registry
> still requires verified media and independent labels. The current focused
> automated checks passed, but do not establish model accuracy or real-device
> speech quality.

# M3-W4-T3 — Grounded Answer Accuracy, Speech Quality and Performance

## 1. Task information

- Task: M3-W4-T3 / Issue #52
- Owner: Member 3 — AI Assistant & Backend
- Priority: P0
- Status: In progress — preliminary evaluation
- Target branch: develop

## 2. Objective

Evaluate grounded visual answers, English/French speech accuracy,
uncertainty behavior, and local pipeline performance.

This report separates automated evaluator verification, local
synthetic-image experiments, and final integrated acceptance.

## 3. Evaluation implementation

Implemented:

- Versioned 24-case bilingual evaluation registry.
- Six tuning and eighteen held-out case specifications.
- Grounded-answer scoring and hallucination reporting.
- Uncertainty and historical-answer scoring fields.
- Independent-review requirement for ambiguous questions.
- WER and CER calculations.
- Latency and resource measurement reporting.
- Separation of English/French, tuning/held-out, and
  real/mock measurements.

Automated verification: 39 targeted pytest tests passed.

These tests validate evaluation code, not model accuracy.

## 4. Local real-model pilot

Environment:

- Whisper Small via faster-whisper 1.1.1.
- Qwen2.5-VL 3B via local Ollama.
- Piper English LJSpeech and French MLS voices.
- Existing synthetic sign images from test-data/vision.
- Existing local microphone recordings.
- Local execution only; no real mobile/retrieval integration.

### Results

| Metric | English | French |
|---|---:|---:|
| STT including load | 5.00 s | 5.24 s |
| VLM | 55.99 s | 58.80 s |
| TTS including load | 5.77 s | 2.65 s |
| Total | 67.02 s | 66.88 s |
| Pilot WER | 0.00% | 0.00% |
| Pilot CER | 0.00% | 0.00% |
| Image review | Yes | Yes |
| Speech listening review | Yes | Yes |

English image answer: EMERGENCY EXIT.

French image answer: ENTRÉE RÉSERVÉE.

The reviewer confirmed both displayed sign readings and reported
that both generated answers were understandable and in the
appropriate language.

The English response did not assert the question's unverified
Montreal Station location.

The French response repeated the STT-recognized station name
in its uncertainty statement, without establishing the
location from the image.

### Transcription limitations

Pilot WER/CER is based on user-entered reference sentences.
Both entered references matched the recognized outputs.

The French reference requires additional independent
confirmation because earlier experiments suggested confusion
between "très"/"près" and "montériale"/"Montréal".

Do not interpret these two pilot results as general STT accuracy.

### Latency interpretation

VLM inference dominated these local sequential runs.
Each language has only one run, so no meaningful performance
distribution or validated p95 is established.

The measurements do not include real mobile upload,
M2 retrieval, network delivery, phone playback, or simultaneous
vision workloads.

The local CPU execution is not yet validated for
low-latency navigation assistance.

## 5. Existing Member 2 evaluation evidence

The existing M2 retrieval report describes a separate labeled
synthetic collection of 500 observations and 40 queries.
Its retrieval metrics must not be presented as M3 answer
accuracy, and its integration into a real visual Q&A lifecycle
still requires dedicated verification.

## 6. Remaining work

- Populate independently labeled EN/FR held-out cases.
- Verify real camera pixels and session-scoped evidence IDs.
- Evaluate current, historical, stale, absent, ambiguous,
  low-quality, and unsupported/safety evidence.
- Report grounded correctness, hallucinations, and
  appropriate uncertainty with reviewed denominators.
- Verify speech references and measure broader real EN/FR
  WER/CER.
- Complete TTS intelligibility and playback review with
  independent volunteers.
- Measure real integrated stage timings, median/p95,
  resource peaks, queue effects, and failures.
- Coordinate M2 retrieval and M1 mobile/feedback integration.
- Run final regression and integration verification.
- Obtain PR review and merge into develop.

No final held-out answer-accuracy percentage, real mobile
end-to-end latency, or production readiness claim is made.

## 7. Reproduction

From repository root:

    python -m pytest backend/tests/test_m3_w4_t3_dataset.py backend/tests/test_m3_w4_t3_scoring.py backend/tests/test_m3_w4_t3_speech.py backend/tests/test_m3_w4_t3_performance.py -v

    python -m backend.scripts.evaluate_grounded_answers --report

    python -m backend.scripts.evaluate_speech_accuracy --report

    python -m backend.scripts.evaluate_pipeline_performance --report

Raw local pilot records:

- backend/evaluation/m3_w4_t3/local_pilot_results_v1.csv
- backend/evaluation/m3_w4_t3/local_pilot_metrics_v1.json

Private recordings, generated answer WAVs, model weights,
and credentials remain outside Git.
