## Issue #18 — LiveKit ingestion

- `VisionWorker.start_session(session_id, token_provider=...)`: trusted backend-coordinated startup.
- `VisionWorker.stop_session(session_id)`: stop receiving, clear queue and close resources.
- `VisionWorker.get_health()`: internal diagnostic snapshot, not a public API.
- `LiveKitSubscriber` accepts only room `visionassist_<UUID>`, identity `vision_<UUID>`, publisher `camera_<UUID>` and camera video tracks. Tokens are supplied by Member 3, not generated here.
- Bounded frame queue defaults to 30. On loss of track, older queued frames are discarded.
- `python -m vision.scripts.livekit_ingestion_cli --mode synthetic --frames 40 --queue-size 3`: deterministic synthetic ingestion check (NOT real media).
- `python -m vision.scripts.livekit_ingestion_cli --mode live --session-id <UUID>`: smoke test with environment-provided authorized credentials. **Never copy tokens into documentation or logs.**
- See `docs/testing/m2-w1-t2-livekit-ingestion-report.md` for required real Android acceptance tests.
