# Tested Local AI Model Manifest

Status: provisional; final acceptance checks remain open.
Test date: 2026-10-28.
Measured results: docs/testing/m3-w1-ai-hardware-feasibility.md.
Package snapshot: backend/requirements-ai-tested.txt.

## Platform

Python 3.11.15 on Windows.
Intel i7-8750H, 31.7 GB RAM, GTX 1050 Ti Max-Q 4 GB.
STT and tested Ollama inference used CPU.
GPU feasibility and complete peak memory measurements remain unverified.

## Speech recognition

- Source: https://huggingface.co/Systran/faster-whisper-small
- Checkpoint: multilingual Whisper small, CTranslate2 format.
- Revision: 536b0662742c02347bc0e980a01041f333bce120
- model.bin: 483546902 bytes.
- SHA-256: 3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671
- Model checksum matched repository metadata.
- Runtime: faster-whisper 1.1.1 / CTranslate2 4.8.4.
- Settings: CPU, int8, beam size 5, supplied en/fr, VAD enabled.
- License and attribution references are recorded in ATTRIBUTION.md.
- Transcription inaccuracies and failed automatic language detection are
  documented in the testing report. Reliable bilingual accuracy is not claimed.

## Image-language model

- Source: https://ollama.com/library/qwen2.5vl:3b
- Tested tag: qwen2.5vl:3b.
- Full local manifest digest:
  fb90415cde1ef08aa669ae74b082d49b158729b6db1ab183c941417d507e71a1
- Reported artifact size: 3200627168 bytes.
- Quantization: Q4_K_M.
- Runtime: Ollama 0.40.11, local HTTP API.
- License reported by ollama show: Apache License 2.0.
- Tested context: 4096 tokens, temperature 0.
- Demo output cap: 180 tokens.
- Accepts real image bytes encoded as base64.
- Tag names can change; verify the digest when reproducing this configuration.
- CPU latency is substantial for different images.
- Repeated-image latency must not be presented as new-frame performance.
- Unsupported visual details occurred; output requires grounding checks.

## Speech synthesis

Runtime: piper-tts 1.8.0.
Installed package metadata reports GPL-3.0-or-later.
Runtime source: https://github.com/OHF-Voice/piper1-gpl

Voice source: https://huggingface.co/rhasspy/piper-voices

English:
- en_US-ljspeech-medium.
- Model card identifies the LJSpeech dataset as public domain.
- ONNX bytes: 63531379.
- ONNX SHA-256:
  6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22
- JSON bytes: 4972.
- JSON SHA-256:
  141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860

French:
- fr_FR-siwis-medium.
- Model card identifies SIWIS dataset license as CC-BY 4.0.
- Model card states fine-tuning from the English lessac medium voice.
- Required attribution and upstream training provenance must be retained
  and reviewed before final model approval.
- ONNX bytes: 63201294.
- ONNX SHA-256:
  641d1ab097da2b81128c076810edb052b385decc8be3381814802a64a73baf99
- JSON bytes: 4875.
- JSON SHA-256:
  39479916c2db192b5ac9764daddd0c744d83e023ad890c6976c0633ae4df8959

Voice files were independently compared against pinned source metadata; see voice_sources.json. This includes the selected MLS replacement.
A dataset license is not by itself a complete checkpoint license review.

Both voices generated mono PCM16 WAV at 22050 Hz.
The tester reported both standalone samples clear.
The tester also confirmed both full-demo answer WAVs were clear.

## Prototype runtime interfaces

These describe the CLI prototype, not an approved public API contract.

- STT library: audio file -> supplied en/fr language -> transcript.
- Input normalization: mono PCM16 WAV at 16000 Hz.
- VAD rejects inputs with no detected speech before requesting VLM inference.
- VLM: POST http://127.0.0.1:11434/api/generate.
- Request includes model, prompt, base64 image, stream=false and options.
- Response text is read from response; empty/truncated answers are rejected.
- TTS library: answer text and selected language voice -> local WAV.
- Client-facing transport and playback representation require Member 1 agreement.
- Secure evidence-image delivery requires Member 2 agreement.
- No second public API or evidence retrieval subsystem is introduced.

## Operating limits

Run only one smoke demo at a time.
Models are invoked sequentially. A Windows process lock permits one smoke-helper run at a time.
Ollama can retain its model for 15 minutes.
The demo has a 600-second VLM request timeout.
The local helper enforces 10 MiB per input file and 30 seconds of decoded audio. Duration is checked after decoding. Pixel-dimension limits remain unvalidated. This is a trusted local smoke-test helper.

## Verification summary and remaining gates

- Fresh Python environment installation and EN/FR inference passed using
  existing checkpoints and the existing Ollama service.
- Selected voice files match pinned source metadata in voice_sources.json.
- Seven saved CLI checks passed, including silence, invalid inputs,
  concurrency and input limits.
- Attribution and source references are recorded in ATTRIBUTION.md.
- Real room-noise rejection was confirmed for French.
- Specific EN/FR no-evidence image tests passed.
- French transcription errors and other VLM grounding failures remain open.
- Current CPU latency is variable and can exceed two minutes.
- Final demo-machine confirmation and teammate handoffs remain pending.
- Reviewed PR and merge into develop remain pending.

## Updated French selection

The demo now selects fr_FR-mls-medium instead of fr_FR-siwis-medium.
The preceding SIWIS measurements and hashes are historical evidence.
MLS model card: https://huggingface.co/rhasspy/piper-voices/blob/5041a7a49ae5b3a0f30e6837769eb03fdbb231bd/fr/fr_FR/mls/medium/MODEL_CARD

The model card reports training from scratch using the MLS dataset
under CC-BY 4.0. Attribution and license references must accompany the
model decision. Piper runtime remains GPL-3.0-or-later.

Standalone test: load 7.98 s, synthesis 0.70 s, audio duration 3.92 s.
Output: mono PCM16 WAV, 22050 Hz.
The tester confirmed standalone and full-pipeline MLS audio were clear.
Full French pipeline with MLS: 142.24 s; CPU latency remains a limitation.

Pinned voice repository revision: 5041a7a49ae5b3a0f30e6837769eb03fdbb231bd

- File: fr/fr_FR/mls/medium/fr_FR-mls-medium.onnx
  Bytes: 76733750
  SHA-256: 0ed223f78466917f2bae05ee90096ce69ab1fdeb251f55590d0e7422d234e162

- File: fr/fr_FR/mls/medium/fr_FR-mls-medium.onnx.json
  Bytes: 7036
  SHA-256: 252b0b0a6e4cc4949e23eccb956f9c779986c32f934f2f7e2191e5fdc2edca61

## Latest structured-output behavior

The local Ollama generate request includes a JSON schema requiring
evidence and uncertainty string fields. The helper validates both fields
and supplies language-specific headings before TTS.
Malformed, empty or truncated responses stop before speech generation.

Latest EN/FR sign tests correctly recognized the text and avoided claiming
the station location was visually established. French clear-speech STT
also matched the accented target sentence. Earlier fast/unclear speech
failures and other grounding failures remain relevant limitations.
See the testing report for measured results.

## Input validation update - 2026-11-05

The trusted local helper now accepts decoded PNG/JPEG images only, up to 10 MiB,
2048 pixels per edge and 2097152 total pixels. It checks dimensions and decodes
the image before speech/model inference, then sends the same validated bytes
to the VLM. These are conservative helper input limits, not a claim that the
selected model performs well at every accepted resolution. PyAV is already
pinned in requirements-ai-tested.txt; no new dependency is introduced.

Run the input, CLI and output checks in the existing pinned AI environment:

    python -m unittest backend.tests.check_ai_inputs backend.tests.check_ai_output backend.tests.check_ai_smoke_cli -v

Image limit/decoding tests do not validate model grounding or memory capacity.
The whole-runtime resource and live acceptance gates remain open.
