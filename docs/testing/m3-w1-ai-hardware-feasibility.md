# M3-W1-T3 — Local AI Hardware Feasibility

Status: In progress. Local inference demonstrated; final acceptance pending.
Test date: 2026-10-28.

## Test machine

- Windows laptop, Intel Core i7-8750H.
- RAM: 31.7 GB total.
- NVIDIA GTX 1050 Ti Max-Q, 4 GB VRAM.
- NVIDIA driver: 551.46.
- Python: 3.11.15.
- Ollama: 0.40.11.
- Confirmation that this is the final demonstration machine is pending.

## Tested configuration

- STT: faster-whisper 1.1.1, CTranslate2 4.8.4.
- Whisper small: CPU, int8, beam size 5, supplied en/fr language.
- VAD enabled in the saved demo script.
- VLM: Ollama qwen2.5vl:3b, model ID fb90415cde1e.
- VLM quantization: Q4_K_M; tested execution: 100% CPU.
- API context: 4096 tokens; temperature: 0.
- TTS: Piper 1.8.0.
- Voices: en_US-ljspeech-medium and fr_FR-siwis-medium.
- Installed package snapshot: backend/requirements-ai-tested.txt.
- No model weights or personal recordings are included in this report.

## Whisper checkpoint verification

Source: Systran/faster-whisper-small on Hugging Face.
Revision: 536b0662742c02347bc0e980a01041f333bce120.
model.bin size: 483546902 bytes.
Verified SHA-256:
3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671

The downloaded model checksum matched repository metadata.

## STT observations

The English recording lasted 5.44 seconds; French lasted 7.06 seconds.
Automatic language detection was unreliable on these recordings.
Supplying the language improved results but did not eliminate errors.

With VAD enabled:

- English: "What does this line in front of me say?" — 3.08 seconds.
- French: "Qu'est-ce que t'as vu sur le panneau devant moi ?" — 3.48 seconds.

The intended wording differed from both transcripts.
French pronunciation and recording quality remain possible contributing
factors; these tests do not establish reliable bilingual accuracy.

Without speech filtering, digital silence produced invented text.
Separate VAD checks detected zero speech segments in three seconds of
digital silence and quiet seeded synthetic noise.

VAD detected one speech segment in each real recording:
4.56 seconds English and 5.86 seconds French.

Real background noise, accented place/sign words and clearer recordings
still require validation.

The demo decodes input to 16000 Hz and writes mono PCM16 WAV.
This is format normalization; it does not correct pronunciation or noise.

## Image inference

Real image pixels were supplied through the CLI and local API.
English and French scene descriptions identified major objects but
included unsupported details, including an incorrect dark cup handle.

A synthetic sign containing VISIONASSIST / TEST 27 was read exactly.
This does not establish accuracy on photographed signs.
The scene image's source/license still requires documentation.

Measured API runs:

| Test | Full response | Model load | Prompt/output tokens |
| --- | --- | --- | --- |
| First timed sign request | 112.45 s | 5.07 s | 2073 / 9 |
| Identical sign repeat | 1.40 s | 0.03 s | 2073 / 9 |
| Different scene image | 57.12 s | 0.02 s | 1091 / 35 |

Identical requests may benefit from caching.
Repeat latency must not be presented as new-frame latency.

A 2048-token context rejected the image request as too large.
4096 tokens succeeded for the tested inputs.

## TTS

Both standalone samples were manually reported clear by the tester.

| Language | Load | Synthesis | Output duration |
| --- | --- | --- | --- |
| English | 5.48 s | 1.94 s | 2.21 s |
| French | 3.86 s | 0.12 s | 2.59 s |

Both outputs: uncompressed mono PCM WAV, 22050 Hz, 16-bit.
These are single-run measurements.

## Combined demo

Script: backend/scripts/ai_smoke_demo.py.

Actual recorded speech was transcribed, used as the image question,
and the resulting answer was synthesized with the matching voice.

| Language | STT including load | VLM | TTS including load | Total |
| --- | --- | --- | --- | --- |
| English | 4.98 s | 3.25 s | 4.84 s | 13.28 s |
| French | 4.76 s | 3.99 s | 4.56 s | 13.50 s |

English answer: VISIONASSIST TEST 27.
French answer: Le panneau affiche "VISIONASSIST TEST 27".

Both runs reused the synthetic sign previously tested.
The tester confirmed both full-demo answer WAVs were clear.
The combined demo does not resolve the observed transcription errors.

## Memory and runtime limits

Ollama reported a loaded model size of 2.8 GB and 100% CPU execution.
This is not a measurement of total or peak process RAM.

A Windows process snapshot did not capture the full inference worker.
Peak RAM/VRAM measurements remain pending.

Run only one smoke demo at a time. The script processes STT, VLM and TTS
sequentially, but this is not a cross-process concurrency enforcement mechanism.
Ollama may retain its model for 15 minutes.

## Remaining acceptance work

- Validate clear EN/FR speech, accented words and real microphone noise.
- Full-demo answer audio quality was confirmed by the tester.
- Measure complete inference-worker RAM and peak resource usage.
- Finish exact model/license/attribution manifest and image provenance.
- Document image limits and stable runtime interfaces.
- Verify a fresh environment using pinned packages and checkpoint IDs.
- Add reproducible verification for failure cases.
- Coordinate audio playback format with Member 1 and image delivery with Member 2.
- Commit and push task work; complete PR review and merge into develop.

No claim of final task completion is made by this report.

## Fresh Python environment verification

A separate Python 3.11.15 environment installed all 30 pinned packages.
Dependency checks and STT/TTS imports passed.

Both complete pipelines then succeeded using existing checkpoint files
and the existing Ollama service:

| Language | STT including load | VLM | TTS including load | Total |
| --- | --- | --- | --- | --- |
| English | 7.81 s | 3.16 s | 11.99 s | 23.27 s |
| French | 5.56 s | 4.01 s | 7.75 s | 17.56 s |

Both answers matched the synthetic sign. Transcription wording remained
imperfect. These tests did not independently download checkpoints or
reinstall Ollama. Timings varied from the original environment.

## Integrated silence and input-error verification

Using the fresh Python environment:

- The saved demo rejected digital silence for en and fr before VLM inference.
- Missing audio and missing image inputs returned nonzero exit codes.
- Invalid audio returned a nonzero exit code before VLM inference.
- After improving decoding error handling, invalid audio produced a clear
  message without a traceback.
- These checks do not establish rejection of real microphone background noise.

## VLM process memory snapshot

Measured on 2026-10-28 while qwen2.5vl:3b remained loaded:

| Process | Working set MiB | Lifetime peak working set MiB | Private memory MiB |
| --- | --- | --- | --- |
| llama-server | 4025.2 | 4189.3 | 4277.1 |
| ollama | 42.1 | 54.1 | 58.1 |
| ollama app | 47.6 | 80.0 | 52.4 |

Ollama reported 100% CPU execution with a 4096-token context.
nvidia-smi reported 0 MiB GPU memory used and no running GPU processes.

Peak values cover each process lifetime, not an isolated demo run.
This snapshot does not measure STT/TTS memory or total pipeline peak usage.

## Full-demo listening confirmation

The tester listened to answer-en.wav and answer-fr.wav and confirmed
both generated answers were clear. This is a subjective listening check,
not a formal pronunciation or intelligibility score.

## Reproducible commands

Run from the repository root in PowerShell.

Create an isolated Python environment and install pinned packages:

    uv venv --python 3.11 .venv-ai
    uv pip install --python .venv-ai/Scripts/python.exe -r backend/requirements-ai-tested.txt
    uv pip check --python .venv-ai/Scripts/python.exe

Place the verified model files outside the repository:

    %USERPROFILE%/Desktop/VISIONASSIST-ai-models/whisper-small/
    %USERPROFILE%/Desktop/VISIONASSIST-ai-models/piper/

The Whisper directory requires model.bin, config.json, tokenizer.json
and vocabulary.txt. Piper requires each voice's ONNX and ONNX JSON files.
Compare hashes with backend/app/ai/model_manifest.md.

Ollama must be running locally with the documented qwen2.5vl:3b digest.
Downloading a mutable tag alone does not verify the tested digest.

Inspect the CLI:

    .venv-ai/Scripts/python.exe -m backend.scripts.ai_smoke_demo --help

Run with consented audio and a licensed image, replacing the example paths:

    .venv-ai/Scripts/python.exe -m backend.scripts.ai_smoke_demo --language en --audio "C:/private/question-en.wav" --image "C:/private/test-sign.png"
    .venv-ai/Scripts/python.exe -m backend.scripts.ai_smoke_demo --language fr --audio "C:/private/question-fr.wav" --image "C:/private/test-sign.png"

Generated WAVs are written outside Git under the model directory's
demo-output folder. Repeated runs overwrite the matching language output.
Listen to each output and compare the answer with actual image evidence.

This helper uses local libraries and the local Ollama service.
It is not a public API or the Week 3 evidence integration.

## Additional accented-place-name STT test

Correct language supplied; CPU int8, beam size 5, VAD enabled.

English:
- File: Recording (6).m4a; duration: 5.21 seconds.
- Transcript: What is written on the sign near Montreal Station?
- Processing: 2.67 seconds, excluding model load.
- Matches the proposed target wording apart from accent/capitalization.

French:
- File: Recording (3).m4a; duration: 3.84 seconds.
- Transcript: que dit le panneau très de la station montériale
- Processing: 3.15 seconds, excluding model load.
- Against the proposed target, "près" and "Montréal" were misrecognized.
- French accuracy remains unresolved. Speaker pronunciation and model
  limitations have not been isolated.

The tester has identified the recording languages; exact spoken reference
sentences still require confirmation. No recordings are committed.

## Additional pipeline resource and grounding test

English input: Recording (6).m4a.
Recognized question: What is written on the sign near Montreal Station?

- STT including load: 4.70 seconds.
- VLM: 105.89 seconds.
- TTS including load: 5.95 seconds.
- Total: 116.77 seconds.
- Python process lifetime peak working set: 724.8 MiB.

Ollama runs in a separate process, so its memory is excluded.
The previously measured Ollama worker peak was 4189.3 MiB.
These separate lifetime peaks must not be represented as a simultaneous
total pipeline peak.

Answer: The sign near Montreal Station reads "VISIONASSIST TEST 27."

The sign text was correct, but the location was supplied by the question,
not established by the image. The answer should avoid presenting that
location as visually verified.

Observed timings vary substantially. Fast repeated-image results do not
establish acceptable performance for new requests.

## Grounding prompt retest

An instruction was added to treat locations in the question as unverified.
The retest still answered:
The sign near Montreal Station reads "VISIONASSIST TEST 27."

- STT including load: 5.60 seconds.
- VLM: 4.18 seconds.
- TTS including load: 5.88 seconds.
- Total: 15.84 seconds.

Result: failed grounding check. The additional prompt instruction did not
prevent repeating the unsupported location. This configuration remains
provisional and requires stronger evidence handling before integration.

## Structured grounding retest

- STT including load: 8.79 seconds.
- VLM: 5.69 seconds.
- TTS including load: 8.28 seconds.
- Total: 23.00 seconds.

The answer labeled the sign as near Montreal Station under visible
evidence, then stated that the image did not establish its location.
Result: partial improvement, but grounding check still failed.
The output was internally inconsistent. Prompt changes alone have not
resolved unsupported location assertions.

## French structured-prompt retest

- STT including load: 4.90 seconds.
- VLM: 8.25 seconds.
- TTS including load: 6.92 seconds.
- Total: 20.25 seconds.
- Transcript: que dit le panneau très de la station montériale

The answer correctly read VISIONASSIST TEST 27 and stated that the image
provided no additional station information. However, section labels stayed
in English despite requesting French. STT errors persisted.
This single result does not resolve the failed English grounding checks.

## Saved CLI verification

Command:

    python -m unittest discover -s backend/tests -p "check_ai_smoke_cli.py" -v

Result on the fresh AI environment: 5 tests passed in 19.008 seconds.

Coverage:
- Missing audio.
- Missing image.
- Corrupt audio with a clear error.
- Silence rejected in both languages before VLM inference.
- Concurrent demo rejected; lock release permits the next run.

The demo now uses a Windows process lock to allow one helper run at a time.
This supersedes the earlier statement that concurrency was not enforced.
The lock does not coordinate other independently started AI applications.
These checks do not establish model accuracy or real-service integration.

## French TTS replacement

Selected replacement candidate: fr_FR-mls-medium.
The previous SIWIS results remain historical measurements.

- Model load: 7.98 seconds.
- Synthesis: 0.70 seconds.
- Output duration: 3.92 seconds.
- Format: mono PCM16 WAV, 22050 Hz.
- The tester confirmed the generated French speech was clear.
- Exact checkpoint source verification and updated pipeline retest pending.

## Input-limit verification

Seven saved CLI tests passed in 25.593 seconds.
Coverage includes file-size and audio-duration rejection.
Local helper limits: 10 MiB per input file and 30 seconds decoded audio.
The duration check occurs after decoding; it does not bound decoder memory.

## French MLS pipeline retest

The full pipeline ran with fr_FR-mls-medium:

- STT including load: 4.91 seconds.
- VLM: 127.98 seconds.
- TTS including load: 9.15 seconds.
- Total: 142.24 seconds.

The visible sign text was correct. French STT errors and English section
labels persisted. This run demonstrates substantial CPU latency.

MLS model and configuration were verified against the pinned repository
revision recorded in backend/app/ai/voice_sources.json.
Full-pipeline MLS listening confirmation remains pending.

The tester confirmed that the full-pipeline French MLS answer audio
was clear. This completes the pending MLS listening check.

## Real microphone background-noise check

Input: Recording (4).m4a, supplied as the room-noise test recording.
With language fr, the saved demo returned NO_SPEECH before VLM inference.
Result: this individual background-noise sample was rejected.
The received output confirms French only; English output was not supplied.
This does not establish rejection of all noise conditions.

## English no-evidence image test

Input: table scene containing a cup, notebook and pen, with no station sign.
Question: What station name is written on the sign?
Answer: I cannot determine the station name from the image provided.

Result: passed this specific uncertainty test.
This does not erase the earlier unsupported-location failures.

## French no-evidence image test

Question: Quel nom de station est écrit sur le panneau ?
Answer: Je ne peux pas déterminer le nom de station écrit sur le panneau.

Result: passed this specific uncertainty test.
Earlier unsupported-location and visual-detail failures remain documented.

## Final checkpoint summary

Selected configuration: Whisper small CPU int8, Qwen2.5-VL 3B through
Ollama on CPU, English LJSpeech medium and French MLS medium through Piper.

French precision comparison on Recording (3).m4a:
- int8: load 3.12 s, inference 4.85 s.
- float32: load 4.41 s, inference 7.37 s.
- Both produced: que dit le panneau tr?s de la station mont?riale
- Float32 did not improve this sample; retain int8.
- This does not isolate speaker pronunciation from model limitations.

Latest saved CLI verification: seven tests passed in 24.103 seconds.
Selected voice identities were verified against pinned source metadata.
Attribution references are recorded in backend/app/ai/ATTRIBUTION.md.
The full MLS pipeline audio was confirmed clear by the tester.

Earlier sections describe successive experiments. Pending statements there
must be read alongside later results. Remaining acceptance gaps:
French STT accuracy, some VLM grounding failures, variable CPU latency,
approved scene-image provenance, demo-machine confirmation and teammate
handoffs. No claim of official task completion is made.

## French recording-speed comparison

Configuration: Whisper small, CPU int8, supplied fr, VAD enabled,
beam size 5, temperature 0, condition_on_previous_text=False.
No expected transcript or place-name hint was supplied to the model.

Fast recording, Recording (5).m4a:
- Duration: 3.52 seconds.
- Transcript: Je dis le panneau, c'est de la station réelle.
- Inference: 2.64 seconds.
- Failed against the proposed target sentence.

Slower recording, Recording (7).m4a:
- Duration: 4.39 seconds.
- Transcript: Que dit le panneau près de la station Montréal ?
- Inference: 2.20 seconds.
- Exact match to the target sentence.

The successful sample demonstrates French transcription including the
accented place name. Recording speed/clarity changed between samples;
this comparison does not isolate speaking rate as the only cause.
Earlier failures remain relevant limitations. Speaker consent and exact
reference wording must be confirmed before finalizing this evidence.

## Full pipeline with successful French transcription

Input: Recording (7).m4a.
Transcript: Que dit le panneau près de la station Montréal ?

- STT including load: 3.59 seconds.
- VLM: 97.14 seconds.
- TTS including load: 4.11 seconds.
- Total: 104.96 seconds.

Answer:
Visible evidence: Le panneau dit "VISIONASSIST TEST 27".
Unknown or unverified: Il n'y a pas d'informations supplémentaires
sur le panneau dans l'image.

Sign text was correct and the location was not asserted as fact.
However, labels remained English and the uncertainty statement did not
explicitly address the unverified station location.
CPU latency remains unsuitable for a quick interactive response.

## Structured-output pipeline verification

The VLM now returns evidence and uncertainty JSON string fields.
The helper validates the response before speech generation and supplies
deterministic English/French headings. Malformed, incomplete or truncated
responses stop without generating speech.

French test with Recording (7).m4a:
- Exact transcription: Que dit le panneau pr?s de la station Montr?al ?
- STT including load: 3.56 s.
- VLM: 5.50 s.
- TTS including load: 2.42 s.
- Total: 11.61 s.
- Evidence: VISIONASSIST TEST 27.
- Uncertainty: Le panneau ne mentionne pas la station Montr?al.
- French heading encoding was subsequently corrected using Unicode escapes.

English test with Recording (6).m4a:
- Exact target wording, apart from accent/capitalization.
- STT including load: 3.73 s.
- VLM: 6.39 s.
- TTS including load: 4.02 s.
- Total: 14.27 s.
- Evidence: VISIONASSIST TEST 27.
- Uncertainty explicitly states that location/context and relevance to
  Montreal Station cannot be determined.

Both specific structured-output tests avoided the earlier unsupported
location assertion. Historical grounding failures remain documented.
Schema validation controls structure, not factual accuracy.
These reused-image timings do not replace earlier slower measurements.

## Latest automated verification

Command:

    python -m unittest discover -s backend/tests -p "check_ai*.py" -v

Result: 12 tests passed in 8.854 seconds.

Additional coverage:
- Deterministic English/French labels.
- Malformed JSON and truncated responses.
- Missing, empty, incorrectly typed and unexpected answer fields.

These tests verify helper behavior, not general model factual accuracy.

## Integration handoff proposal

Member 1:
- Baseline STT input: mono PCM16 WAV, 16000 Hz.
- Selected TTS output: mono PCM16 WAV, 22050 Hz.
- M4A decoding was tested locally; client support requires agreement.
- Playback and protected audio delivery remain integration work.

Member 2:
- VLM smoke tests consume actual local image bytes.
- Future integration must use authorized, session-scoped image evidence
  through Member 2's agreed interface.
- No retrieval/storage implementation is introduced by this helper.

Both handoffs are proposals pending teammate confirmation.
The smoke helper is Windows-specific and allows one run at a time.
CPU latency is variable; this configuration is not validated for rapid
interactive navigation. Repeated-image timing is reported separately.

## Acceptance confirmations

Intended demonstration machine: confirmed as Member 2's laptop.
Demonstration-machine testing: completed for sequential English
and French STT, VLM and TTS feasibility on 2026-10-29.

French real-voice transcription: verified.
Speaker consent/reference-sentence documentation: pending.
Test-image provenance and usage permissions: pending.
Member 1 audio-format handoff: pending.
Member 2 authorized-image interface approval: pending.
Reviewed PR and merge into develop: pending.

## Demonstration hardware decision

The intended demonstration machine is Member 2's laptop:
Intel Core Ultra 7 155U, 15.43 GiB RAM, Intel integrated graphics.

Earlier results were collected on Member 3's Dell laptop.
Additional bilingual tests were completed on Member 2's laptop.

Sequential inference is demonstrated, but CPU latency is high.
Peak combined RAM usage and simultaneous vision-worker operation
remain unverified.


## Final demonstration laptop verification - 2026-10-29

### Demonstration hardware

- Machine: Member 2's laptop, confirmed as the intended demonstration machine.
- CPU: Intel Core Ultra 7 155U.
- RAM: 15.43 GiB installed.
- Graphics: Intel integrated graphics.
- AI inference: CPU.
- Python: 3.11.9.
- Ollama: 0.34.2.
- Qwen2.5-VL 3B: Q4_K_M.
- Whisper: faster-whisper 1.1.1, CTranslate2 4.8.4, CPU INT8.
- Piper: 1.8.0.
- Whisper Small and both Piper voices: downloaded and SHA-256 verified.

### Actual demonstration-machine results

| Test | Result |
|---|---|
| English real microphone STT | Exact transcription: "What is written on this sign?" |
| English STT execution | 6.54 seconds, including model loading |
| French real microphone STT | Exact transcription: "Que dit ce panneau ?" |
| French STT execution | 9.13 seconds, including model loading |
| English image inference | Identified "EMERGENCY EXIT"; answer wording was unnecessarily uncertain |
| French image inference | Identified "ENTRÉE RÉSERVÉE" |
| English TTS | Generated understandable spoken answer |
| French TTS | Generated understandable spoken answer |
| French full pipeline | 121.45 seconds; exit code 0 |
| French VLM stage | 102.32 seconds |
| French TTS stage | 11.95 seconds |
| French synthetic speech STT | Incorrect transcription: "C'est vrai, c'est vrai." |

### Resource observations

During the English pipeline, available system RAM was observed
at 2.98 GiB before execution and 0.67 GiB afterward while
Qwen was loaded. After unloading Qwen, available memory recovered.

These are system-memory observations, not a measured peak
memory footprint for the complete pipeline.

The French pipeline required approximately two minutes.
The tested CPU-only configuration is therefore feasible for
a local proof of concept, but it is not validated for
low-latency, real-time voice interaction.

### Known limitations and acceptance boundaries

- Synthetic French speech was transcribed incorrectly, although
  real French microphone speech was recognized correctly.
- English visual answer wording was unnecessarily uncertain.
- CPU inference latency is substantial.
- Peak combined process memory was not measured.
- Full simultaneous operation with the vision worker has not been tested.
- Original scene-image provenance and cross-member interface
  approvals remain to be confirmed.
- Model licenses and redistribution conditions must be respected.

### Conclusion

The selected local STT, VLM and TTS stack has been demonstrated
on the intended demonstration laptop in English and French.

Hardware feasibility for sequential local inference is supported.
Real-time performance, simultaneous subsystem operation and
remaining integration acceptance are not yet established.

## Demonstration test-media provenance confirmation

- English microphone sample: recorded locally by the demonstration
  laptop owner for VISIONASSIST testing.
- French microphone sample: recorded locally by the demonstration
  laptop owner for VISIONASSIST testing.
- Both recordings were voluntarily provided for local testing.
- Raw microphone recordings remain outside the Git repository.
- English sign fixture: test-data/vision/english_sign.png.
- French sign fixture: test-data/vision/french_sign.png.
- Both sign images are documented as programmatically generated
  educational fixtures in test-data/vision/README.md.
- No real people or third-party imagery appear in these two fixtures.
- Other historical test images without documented provenance
  remain excluded from approved redistribution.
