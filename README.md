# VISIONASSIST

**A voice assistant with eyes for blind and visually impaired people.**
A phone camera streams live video to a laptop. The user asks a question out loud, in English or French ("What's in front of me?", "What did that sign say?"), and hears a short, honest answer based only on what the camera saw, including things it saw a moment ago.

University project, Multimedia Database and Image Processing, Fall 2026–2027.

> VISIONASSIST is a helper, not a replacement for a white cane, a guide dog or other mobility support. It never says that something is "safe", and it says when it is not sure.

---

## What it does

| Requirement | How VISIONASSIST does it |
|---|---|
| Stream live video from a phone | Flutter app publishes the rear camera over **WebRTC** to a self-hosted **LiveKit** server (720p). |
| Keep only useful frames | The vision worker scores each frame for **sharpness, novelty and information** and keeps the useful ones; identical still views reuse earlier analysis. |
| Improve poor images | Dark or low-contrast frames are enhanced with **CLAHE** on the brightness channel before analysis; blurry frames are rejected in favour of the next sharp one. |
| Read signs and spot objects | **PaddleOCR PP-OCRv5** (English and French text) and a **YOLO11s + YOLOE-11s consensus detector** (everyday objects plus doors, stairs, signs, paintings…). |
| Store frames with text, objects and time | **PostgreSQL + pgvector**: each frame's time, OCR text, objects and a multilingual meaning vector. Images are stored on disk, privately. |
| Find frames by time or by meaning | Time-window search, keyword/object search and semantic search (`paraphrase-multilingual-MiniLM-L12-v2`), with recency ranking for "the sign I just passed". |
| Speech in, speech out | **faster-whisper (small)** for English/French speech recognition; **Piper** voices for the spoken answer (English, French). |
| Short, grounded answers | Instant answers from the detector and OCR (about 1 s); detailed descriptions from **Qwen2.5-VL 3B** (local, CPU) only when needed. If the evidence is weak, the answer says so. |
| Remember what it saw | Memory questions ("What did the sign say?") search the recent frames of the session. |
| Two languages | Full English and French: questions, answers, voices and the app interface. |
| Accessible mobile app | Large touch targets, screen-reader labels, high-contrast dark theme, Atkinson Hyperlegible typeface (designed for low-vision readers). |
| Web dashboard | Live status, live camera stream, frame timeline with text/object tags, and question & answer history with the supporting frames. |
| Helper voice call | From the Live Stream page, a helper can talk to the user (for example "stop, there is a step") and hear them back, like a call. Both microphones start muted; while the user records a question, the helper's microphone pauses and comes back on by itself. The call is live only and never recorded. |
| Helper messages | The helper can type a message or tap a quick phrase ("Stop!", "Turn left."); the phone reads it aloud with its own voice, in English or French, and shows it on screen. |
| Phone status | The dashboard shows the phone's battery, network type and video signal quality next to the live video, with a low-battery warning. |
| Vibrations and shake to ask | Distinct vibration patterns tell the user when recording starts and stops, when the answer is ready, when the helper speaks, and when the connection drops. Shaking the phone during a live session starts a question. |
| Trip summary | A dashboard page summarises a session: signs read, objects seen most, and questions with their answers on one timeline with thumbnails; it can be printed or saved as a PDF. |
| Privacy | No face recognition. Faces are blurred before any frame is saved. Old frames can be deleted with the retention tool. |

## How it works

```
 Phone (Flutter)                      Laptop
 ───────────────                      ─────────────────────────────────────────────
 1. Stream   camera ──WebRTC──▶ LiveKit ──▶ Vision worker
                                              • pick useful frames
                                              • enhance dark frames, blur faces
 2. Remember                                  • OCR + object detection
                                              • save to PostgreSQL + image store
 3. Ask      voice ──HTTP──▶ FastAPI ──▶ Whisper (speech → text)
                                       ──▶ find the right frames (time / meaning)
 4. Answer   speaker ◀──────────────── ◀── OCR/detector answer, or Qwen2.5-VL
                                       ◀── Piper (text → speech)
 Dashboard (React) ◀── status, live video, timeline, Q&A history, trip summary

 Helper features (same LiveKit room, live only, never recorded)
 Dashboard mic ◀──audio──▶ phone speaker / phone mic   (talk / mute, walkie-talkie)
 Dashboard message ──data──▶ phone reads it aloud      (EN / FR, quick phrases)
 Phone battery + network ──data──▶ dashboard status bar
```

Questions are answered one at a time, in order: the user hears one answer at a time, and the laptop never runs two heavy models at once.

## Technology

| Part | Technology |
|---|---|
| Mobile app | Flutter (Dart), Riverpod, `livekit_client`, `record`, `just_audio` |
| Streaming | LiveKit (self-hosted, Docker), WebRTC |
| Backend API | Python 3.11, FastAPI, SQLAlchemy, Alembic, JWT authentication |
| Database | PostgreSQL 16 + pgvector |
| Vision | OpenCV, PaddleOCR PP-OCRv5, Ultralytics YOLO11s + YOLOE-11s, sentence-transformers |
| Speech | faster-whisper (small), Piper TTS (`en_US-ljspeech`, `fr_FR-siwis`) |
| Visual language model | Qwen2.5-VL 3B (weights from Ollama, served locally by `llama-server`) |
| Dashboard | React, TypeScript, Vite, TanStack Query, `livekit-client` (live video and helper call) |
| Native Android helper | Small Kotlin code in the app (no extra packages): vibration patterns, battery level, the phone's text-to-speech for helper messages, shake detection |

Everything runs locally on one CPU-only laptop and one Android phone on the same Wi-Fi. No cloud service receives images or audio.

## Repository structure

| Folder | Contents |
|---|---|
| `mobile/` | Flutter Android app |
| `dashboard/` | React dashboard |
| `backend/` | FastAPI API, speech, retrieval and answer pipeline, tests |
| `vision/` | Vision worker: ingestion, frame selection, enhancement, privacy, OCR, detection, embeddings, storage |
| `database/` | Shared SQLAlchemy models and Alembic migrations |
| `infra/` | LiveKit configuration (Docker) |
| `scripts/` | Windows launch and setup scripts |
| `docs/` | Architecture, contracts and test reports |
| `test-data/` | Small sample images used by the vision tests |
| Root `.cmd` files | Double-click helpers for Windows: `UPDATE-PHONE-APP.cmd` (test, build, install the app), `INSTALL-PHONE-APP-ONLY.cmd`, `ALLOW-FIREWALL.cmd` (let the phone reach the laptop), `NETWORK-CHECK.cmd` (network and LiveKit diagnostics), `TUNE-MEMORY.cmd` (limit Ollama and Docker memory) |

## Running the demo (Windows)

**Prerequisites:** Python 3.11 virtual environment in `.venv` with `backend/requirements*.txt` and `vision/requirements.txt`; PostgreSQL 16 with pgvector on port 5433 (database `visionassist`); Docker Desktop (LiveKit); Ollama with `qwen2.5vl:3b`; Node.js (dashboard, `npm ci` once in `dashboard/`); Flutter SDK and Android platform tools (phone app). Copy `.env.example` to `.env` and fill in your own values; never commit `.env`.

1. **Start everything:** `scripts\start-demo.ps1`
   It starts LiveKit for the current Wi-Fi address, checks Ollama, starts FastAPI on port 8000 and the dashboard on <http://127.0.0.1:5173>.
2. **Install the phone app:** connect the phone by USB (USB debugging on) and double-click `UPDATE-PHONE-APP.cmd`. It checks the code, runs the app tests, builds and installs, and stops before installing if anything fails.
3. **Pair the phone:** open the dashboard's Live Stream page and scan its QR code from the app (Settings → Connection).
4. **Sign in or create an account** in the app, start the camera and ask a question.

Accounts can also be created on the laptop with `backend/scripts/create_demo_user.py`.
The dashboard must sign in with the **same account** as the phone; leave the Session ID empty to open the phone's current session.

**Network checklist (new Wi-Fi, hotspot or university network):**

- The phone and the laptop must be on the **same network**. Rerun `scripts\start-demo.ps1` after every network change and scan the QR code again.
- Set the Wi-Fi to a **Private** network in Windows, and run `ALLOW-FIREWALL.cmd` once (it opens ports 8000, 7880–7882 for local devices only).
- University and public Wi-Fi often block devices from reaching each other. Use the phone's hotspot instead (it works even with mobile data off).
- `NETWORK-CHECK.cmd` writes a diagnostic report (addresses, firewall rules, LiveKit log, latest sessions) to `.local\diag\network-check.txt`.

## Tests

| Part | Command |
|---|---|
| Backend | `.venv\Scripts\python.exe -m pytest backend/tests` |
| Vision | `.venv\Scripts\python.exe -m pytest vision/tests` |
| Dashboard | `cd dashboard` then `npm test` |
| Phone app | `cd mobile` then `flutter test` |

Run the test suites while the demo services are stopped: the integration tests use the same local PostgreSQL server.

**Measured on the demo laptop (CPU only):**

| Question type | Typical answer time |
|---|---|
| "What's in front of me?" (detector) | about 1 s |
| Reading a sign (OCR) | under 3 s |
| Memory ("What did the sign say?") | under 1 s once the frame is analysed |
| Detailed description (Qwen2.5-VL) | 30–70 s |

Detailed evaluation reports are in [`docs/testing/`](docs/testing/README.md).

## Privacy and safety

- **No face recognition.** Faces are detected only to blur them, before a frame is written to disk.
- **Private storage.** Frames, audio and answers are served only to the signed-in owner of the session.
- **Retention.** `vision/scripts/maintain_multimedia.py --apply-retention --confirm-delete` deletes frames older than 24 hours from finished sessions.
- **Honest answers.** Uncertain answers say what was verified and what was not; the answer pipeline never claims that a route or obstacle is safe.
- **Helper call.** Microphones start muted, are switched on only by the person speaking, and the call audio is never stored. The vision worker only ever receives the camera video.
- **Consent.** Test only with people who agree to be filmed.

## Known limitations

- Detailed descriptions take 30–70 seconds on a CPU-only laptop; a question asked meanwhile waits its turn.
- The live video shown on the dashboard is not blurred (only saved frames are).
- Unprompted warnings (e.g. "closed door ahead") are not implemented yet; the detector already recognises doors and stairs.
- Designed for a trusted local network (plain HTTP on the LAN), not for public deployment.
- Helper call: with the phone and laptop in the same room and no headphones, sound can echo between them; walkie-talkie muting reduces it, and headphones or distance remove it.
- Helper messages are read with the phone's own Android voice (instant, no laptop load); spoken answers use the Piper voices.

## Team responsibilities

| Member | Responsibility | Main folders |
|---|---|---|
| Lynn Helou | Flutter Android app, React dashboard, LiveKit streaming, accessibility | `mobile/`, `dashboard/`, `infra/livekit/` |
| Chahd Abdallah | Vision worker: frame selection, enhancement, OCR, object detection, multimedia storage, embeddings and retrieval | `vision/`, `docs/vision/` |
| Alaa Awala | FastAPI backend, authentication, sessions, shared database, speech recognition, visual question answering, text-to-speech | `backend/`, `database/` |

See [CONTRIBUTING.md](CONTRIBUTING.md) for the branch and pull-request workflow and [docs/architecture/CODE_OWNERSHIP.md](docs/architecture/CODE_OWNERSHIP.md) for ownership rules.

## Key documents

- [Architecture overview](docs/architecture/overview.md)
- [API contract](docs/contracts/API_CONTRACT.md)
- [Database contract](docs/contracts/DATABASE_CONTRACT.md)
- [Streaming contract](docs/contracts/STREAMING_CONTRACT.md)
- [Phone pairing on the LAN](docs/lan-pairing.md)
- [Test reports](docs/testing/README.md)
