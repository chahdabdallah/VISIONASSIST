# M2-W1-T2 — LiveKit video ingestion verification

Status: **development implementation prepared; real-device integration pending**.

## Environment and components

- Windows 10/11 development workstation (confirm actual OS and hardware at acceptance)
- Python 3.11.9; LiveKit Python SDK `livekit==1.1.21` from pinned Issue 17 environment
- NumPy/OpenCV BGR image data; bounded asyncio frame queue, default capacity 30
- Room: `visionassist_<backend-session-uuid>`
- Camera participant: `camera_<backend-session-uuid>`
- Vision participant: `vision_<backend-session-uuid>`
- Credentials: backend-issued, short-lived, subscribe-only. No API signing key in vision code.

## Development checks

Before this update the user reported **83 passing tests** on 2026-10-28.
After applying this update, record the new pytest result, CLI output and whether recovery tests pass. Do not mark them passed before running them.

Commands from repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest vision\tests -q
.\.venv\Scripts\python.exe -m vision.scripts.livekit_ingestion_cli --mode synthetic --frames 40 --queue-size 3
```

Expected synthetic queue behavior: depth stays <= 3 and dropped-frame counter increases.

## Real-device integration acceptance — NOT YET VERIFIED

1. Record LiveKit server version and address (omit credentials).
2. Obtain session UUID, room name and subscribe-only token from Member 3 trusted coordinator.
3. Connect Python vision subscriber with approved session ID and environment-based credentials.
4. Start Android camera publication; confirm publisher identity, source CAMERA and track SID.
5. Confirm nonzero received frames, OpenCV BGR format and real dimensions.
6. Connect React dashboard simultaneously and confirm continuous reception.
7. Test worker joins before and after publisher starts.
8. Stop/restart camera; confirm no stale observations or duplicate receiver.
9. Simulate temporary network loss and final room disconnection; confirm recovery/controlled failure.
10. End session using backend command; verify worker and queue stop and release all resources.
11. Confirm no raw video file was created, no credentials leaked, and memory usage stays bounded.
12. Attach dates, device model, observed dimensions, queue depth/dropped count, health summaries, screenshots without private content, and defects.

## Open integration dependencies

- Member 1: self-hosted LiveKit server, Android publisher, React viewer.
- Member 3: scoped credentials and trusted session start/stop dispatch.
- Confirm JWT room grant, participant identity and publish/subscribe permissions from the backend; string naming is not sufficient authorization.
- The `FrameCandidate` foundation currently carries `received_at`; `captured_at` fallback must be agreed and represented explicitly in the shared metadata contract before end-to-end acceptance. Do not label worker reception time as authoritative capture time.
