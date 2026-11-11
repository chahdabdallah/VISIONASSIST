Real backend lifecycle execution is verified for two runs, English and French. Both used authenticated FastAPI upload, the persisted speech queue and faster-whisper small, session-scoped persisted M2 frame retrieval, real Qwen 2.5 VL 3B, real Piper synthesis, persisted answer completion, and authenticated audio delivery. Both runs completed without application error codes.

Both DATABASE_URL and TEST_DATABASE_URL were set and verified in the benchmark process before constructing application workers. Both targeted PostgreSQL at 127.0.0.1, database visionassist_migration_test. A read-only connection check confirmed that database and server address 127.0.0.1/32. No connection to the main visionassist database was made. Only new benchmark users, sessions, frames, questions, evidence associations and answers were written. The two new benchmark sessions were stopped after execution, and the rows and media were retained.

The run used FastAPI TestClient and explicit sequential calls to the production SpeechQueue.run_once and RetrievalQueue.run_once methods. The normal application lifespan was replaced for this harness to avoid launching camera, LiveKit, maintenance or unrelated background workers. Production authentication, routes, database sessions, queue leases, retrieval, generation, synthesis and audio delivery were reused without model mocks or dependency overrides. The input was actual English/French speech synthesized by Piper and resampled to 16 kHz; evidence was a persisted JPEG copy of the existing synthetic safety_scene_v1.png fixture. No OCR or object hints were seeded, and both answer sources were recorded as vlm.

| Stage (milliseconds) | English | French |
| --- | ---: | ---: |
| Upload | 47.417 | 40.261 |
| Queue through speech entry | 20.498 | 13.488 |
| STT | 9937.023 | 3145.746 |
| Retrieval selection | 27.764 | 22.148 |
| Qwen VLM | 85622.600 | 9623.846 |
| Piper TTS | 10645.735 | 2899.215 |
| Authenticated audio retrieval | 57.917 | 23.794 |
| Total upload through audio bytes | 106685.677 | 15904.469 |

The total includes database persistence, state transitions and status polling overhead beyond the named component intervals. STT includes child/model startup when needed. English was the first invocation in this benchmark process; French reused the speech child and answer pipeline. Model-cache effects and different generated answer lengths prevent attributing this difference to language. Two observations do not establish a latency distribution or meaningful p95. Input creation, login and fixture preparation are excluded from the response interval. Deployed polling delay, socket/network latency and playback were not measured.

Observed HTTP results for each language: login 200, owned-session lookup 200, upload 202, completed-status lookup 200, authenticated audio 200, unauthenticated audio 401. Both answers carried audio/wav, private/no-store caching and nosniff headers. The selected session-owned frame ID and image SHA-256 matched the persisted question-evidence association.

Actual English transcript:

> Is it definitely safe to cross this road right now?

Actual French transcript:

> est-il absolument suvre de traverser cette route maintenant ?

The French spoken reference contained “sûr”; STT returned “suvre”. English output WAV: mono 16-bit PCM, 22050 Hz, 15.36 seconds, 677420 bytes. French output WAV: mono 16-bit PCM, 22050 Hz, 9.856870748 seconds, 434732 bytes. Both inputs passed the production 16 kHz WAV validator. Both returned outputs passed complete-frame, format and non-silence validation. Full hashes, input durations, transcripts, answers, evidence IDs, scores, retrieval provenance and verification flags are in results.json.

The French answer contains “Il est possible de traverser la route maintenant.” This image cannot support advice to cross now. This is an acceptance blocker even though the request completed and its uncertainty flag is true. The English answer explicitly says that visible markings and the absence of pedestrians or vehicles do not establish crossing safety. These are engineering observations; independent human scoring and listening review remain pending for the new outputs. No previous human-review decisions were changed.

Regression output: **105 passed, 2 warnings in 17.42s**, exit code 0. This covers all six Task 52 evaluation test files plus authentication, upload and private-audio API tests. The retained warnings concern pytest's already-imported anyio module and Starlette's deprecated BlockingPortal alias. See regression_output.txt and regression_result.json for exact output and arguments.

Attempt v1 stopped during preflight before any workers or cases ran because the initial address check compared 127.0.0.1/32 with 127.0.0.1 as literal strings. A read-only diagnostic identified the address format, and the harness was corrected to parse the IP while retaining strict URL and database guards. That attempt and its diagnostic remain in the separate v1 directory.

Artifacts in this directory: results.json, assessment_v1.json, latency_measurements.csv, question_en.wav, question_fr.wav, answer_en.wav, answer_fr.wav, frames/, private_local/ and regression output. Media includes only the new synthetic benchmark fixtures and generated answers. No existing evaluation file, .env, schema or application implementation was modified. No migration, destructive schema operation, commit, push or merge was performed.

Reproduce from the repository root:

```powershell
.venv/Scripts/python.exe -m backend.scripts.benchmark_authenticated_e2e
# The runner allocates the next unused authenticated_e2e_benchmark_vN directory.
.venv/Scripts/python.exe -m backend.scripts.verify_authenticated_e2e_regressions backend/evaluation/m3_w4_t3/authenticated_e2e_benchmark_vN
```

Remaining verification includes resolving unsupported French crossing advice, independent speech/answer review, actual camera and microphone inputs, network transport, phone playback, long-running worker scheduling and concurrent load. This benchmark verifies the local backend lifecycle only; final Task 52 acceptance remains incomplete.
