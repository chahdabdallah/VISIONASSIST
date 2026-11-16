# Apply the Task #18 completion patch

This archive is an **overlay**, not a full repository replacement. It contains only new/updated Member 2 files. Apply on `feature/m2-w1-t2-livekit-frame-ingestion`, after commit `154573a`.

## PowerShell (from VISIONASSIST repository root)

```powershell
$zip = "$env:USERPROFILE\Downloads\VISIONASSIST_task18_completion.zip"
Expand-Archive -LiteralPath $zip -DestinationPath . -Force
.\.venv\Scripts\python.exe -m py_compile vision\worker.py vision\ingestion\livekit_subscriber.py vision\scripts\livekit_ingestion_cli.py
.\.venv\Scripts\python.exe -m pytest vision\tests -q
Get-Content vision\README_task18.md | Add-Content vision\README.md
.\.venv\Scripts\python.exe -m vision.scripts.livekit_ingestion_cli --mode synthetic --frames 40 --queue-size 3
```

If your browser saves the archive elsewhere, adjust `$zip`. Review `git diff` before committing.

## Important

- Do not mark real LiveKit integration as tested from synthetic results.
- No DB/session tables, Flutter/React/FastAPI code, secrets or model weights are changed.
- Existing `FrameBuffer.clear()` from earlier Step 6 is expected; this package does not overwrite your FrameBuffer.
- Preserve untracked Issue 17 evidence and local helper script; avoid `git add .`.
- Live mode: backend securely provisions `VISION_LIVEKIT_WORKER_TOKEN` and `VISION_LIVEKIT_URL` for *local testing only*; production integration uses Member 3 trusted coordinator.
- Validate all event behavior on the team's **pinned** LiveKit SDK/server with actual Android video before PR approval.

## Team integration

Member 3 must invoke `VisionWorker.start_session(session_id, token_provider=trusted_async_provider)` for a new worker process and call `stop_session(session_id)` or `stop()` on termination. The provider must return an authorized token; no signing secret belongs in Member 2 code. Never run two independent workers for the same session.
