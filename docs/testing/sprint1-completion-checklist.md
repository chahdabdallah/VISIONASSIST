# Sprint 1 completion checklist

Updated 2026-11-05. Sprint 1 is not yet fully accepted. Local code corrections
are verified below; real-service evidence and owner sign-off remain separate.
Phone/LiveKit publication, concurrent React/Python reception, controlled storage
automatic quality selection/persistence and coordinated teardown passed on
2026-11-05. Database verification also
passed; the corrected test connection is in the ignored .env.
No migration was needed on visionassist_test. Fresh migration checks used a
separate temporary database that was removed after verification.

## Ordered review follow-up

| Item from the review | Current status | Evidence or next action |
| --- | --- | --- |
| 1. Resolve duplicate backend routes | Code fixed; PostgreSQL regressions passed | Only the canonical sessions router is mounted. Creation, token issuance, status and cleanup share the configured private coordinator. Regression tests reject duplicate method/path pairs and the retired worker-start route. |
| 2. Enable strict TypeScript | Complete locally | Both app and build-tool configs enable strict. Typecheck, lint, all 18 dashboard tests and production build passed. |
| 3. Verify LiveKit Docker Compose | Complete on the local demo setup | Docker/Compose, authenticated API, HTTP, config validation, zero-room stop/start and real Samsung A53 publication passed. See the Docker and live-stream verification reports. |
| 4. Verify simultaneous reception and termination | Core live path complete | One backend UUID carried real Android video to React while Python timestamps advanced. The queue remained bounded at 30. Backend stop produced database/API `stopped`, disconnected publication and an empty LiveKit room. Reconnect/fault-injection variants remain separate follow-up coverage. |
| 5. Finish compatibility evidence | Partially complete | AI image limits and decoding verified by real decoder tests. Upstream vision license inventory added. Weight-specific terms, artifact/license archiving, model peak memory, combined runtime capacity and teammate approvals remain open. |
| 6. Reconcile documentation and final checkout checks | Local documentation corrected; acceptance incomplete | Backend startup, API implementation status and viewer stop guidance describe the canonical implementation. Database, subprocess worker and physical integration checks passed. Model capacity, artifact licensing and owner approvals remain open. |

## What changed

The router previously registered development lifecycle/token handlers before
the newer coordinated implementation. Requests reached the earlier handlers,
which omitted persisted session language, returned unavailable camera status,
and could call a session stopped without LiveKit-room cleanup. The public
application now mounts only `backend/app/api/sessions.py` for those operations.
The older public worker-start route is not registered, preventing a separate
in-process coordinator from starting workers outside the canonical lifecycle.

Backend startup must configure `WORKER_COMMAND` for
`backend.app.services.vision_worker_adapter`. See `backend/README.md` and the
safe `.env.example`. Older launchers that call `/worker/start` need to use the
single create-session flow instead. Without an available coordinator, session
creation fails with 503; it must not silently fall back to an unmanaged worker.

The canonical language persistence, observed camera activation and cleanup
implementations already existed. Route selection is now covered locally;
the existing PostgreSQL tests, including a new persisted-language assertion,
remain necessary to validate those paths against the real schema.

The local AI helper accepts PNG/JPEG files up to 10 MiB, 2048 pixels on either
edge and 2097152 total pixels. Invalid data stops before inference. It passes
the validated bytes unchanged to the image model. These bounds do not establish
accuracy or peak memory at the maximum accepted size.

## Checks executed in this pass

| Check | Actual result |
| --- | --- |
| Backend foundation and routing regressions | 14 passed, 1 PostgreSQL test skipped |
| Focused routing/session/runtime/cleanup checks | 25 passed, 49 database tests skipped |
| Combined backend and vision pytest suite with actual PostgreSQL | 511 passed, 0 failed, 0 skipped; 1 dependency deprecation warning |
| Fresh database migrations, repeated upgrade, downgrade and re-upgrade | Passed; temporary verification database removed |
| Dashboard strict typecheck | Passed |
| Dashboard lint | Passed |
| Dashboard Vitest | 5 files, 18 tests passed |
| Dashboard production build | Passed; existing large-bundle warning remains |
| Private adapter round trip and real vision-worker lifecycle without network | 2 passed using the existing vision environment via WORKER_TEST_PYTHON |
| Pinned AI environment input/structured-output/CLI checks | 21 passed, including real PNG/JPEG decoding, limits, invalid input, silence and locking |
| Flutter analysis and widget tests | Analysis passed with no issues after debug-logging correction; 2 widget tests passed |
| Physical Android -> LiveKit -> React/Python verification | Passed with a Samsung A53; the dashboard played 720 x 1280 video while backend frame timestamps advanced |
| Controlled real-frame PostgreSQL/JPEG round trip | Passed; metadata and decoded dimensions matched, then the test row and JPEG were removed for privacy |
| Coordinated stop and room cleanup | Passed; API/database stopped, camera publication false and room participant count zero |
| Automatic selection/persistence implementation | Complete for Sprint 1 scope: 54 focused tests, real PostgreSQL/JPEG integration and a physical Samsung A53 run passed; the final run persisted 124 scored frames with 124 decodable JPEGs, then removed both copies for privacy |

Commands run from the repository root except npm commands, which run in dashboard:

```powershell
.venv/Scripts/python.exe -m pytest backend/tests vision/tests -q -rs
.venv_ai_check/Scripts/python.exe -m unittest backend.tests.check_ai_inputs backend.tests.check_ai_output backend.tests.check_ai_smoke_cli -v
# In dashboard/
npm run typecheck
npm run lint
npm run test
npm run build
# In mobile/
flutter analyze --no-pub
flutter test --no-pub
```

The initial local run skipped database tests because TEST_DATABASE_URL was
unavailable. After the connection was corrected, the full suite passed with
no skips. Five legacy auth/session tests needed their media/coordinator setup
aligned with the canonical router; authorization and grant checks remain.
The private subprocess fixture accepts WORKER_TEST_PYTHON and uses the existing
vision environment. No dependencies were installed. Fresh migration checks
passed in a temporary database; the visionassist_test schema was unchanged.
No new model inference or APK build is claimed here. The physical-device result
is limited to streaming, bounded ingestion, controlled persistence and teardown.
See [the database report](sprint1-database-verification-2026-11-05.md) for evidence.
See [the live-stream report](sprint1-live-stream-verification-2026-11-05.md) for
the physical-device evidence and its explicit limitations.

## Remaining live verification procedure

1. **Completed 2026-11-05:** make a dedicated PostgreSQL test database available privately through
   `TEST_DATABASE_URL`. Run the real database tests against the migrated schema;
   verify the single Alembic head and fresh-database migration separately.
2. Use the documented Docker Compose LiveKit setup with private server keys
   and the reachable LAN node IP. Record image/server version, actual startup,
   phone reachability and required network/firewall settings.
3. **Completed 2026-11-05:** Start one FastAPI process with the configured private worker adapter and
   matching LiveKit settings. Authenticate and create a French session. Confirm
   the stored language remains fr, the UUID/room/identities match the contract,
   and exactly one worker is dispatched. Do not use the retired worker endpoint.
4. **Completed 2026-11-05:** Give the camera token to the phone and let React request its own viewer token.
   Confirm changing real phone video while the same session's Python reception
   timestamps continue advancing. Record both subscribers in the same room.
5. Verify worker-before-camera and camera-before-viewer joins, permission denial,
   repeated camera Start/Stop, publisher reconnect, temporary network loss and
   terminal disconnect recovery. Confirm bounded queue depth and no duplicate
   receiver tasks. Record observed results rather than only HTTP success.
6. **Completed 2026-11-05:** Request backend stop, poll status until stopped, and independently verify
   room deletion, video termination, worker exit, empty queue and released camera
   resources. Verify no automatic reconnect restarts the stopped session.
7. Attempt viewer issuance as another user and after stop; confirm rejection.
8. Measure each required model's initialization, inference and peak process
   memory on the actual demo machine. Then measure the full concurrent runtime
   with LiveKit, PostgreSQL, backend, Python vision, React and local STT/VLM/TTS.
   Separate cached/repeated requests from new-image latency.
9. Obtain the affected members' approval of contracts, embedding model/dimension,
   bounding-box conventions, migration/transaction ownership and audio/image
   interfaces. Review the final diff and use the team's PR-to-develop workflow.
   No approval or PR merge is claimed by this local change.

## Evidence reconciliation

The 2026-11-04 integration report is historical evidence of real video and worker
operation. Earlier reports' pending statements must be read alongside that
newer report. Those results do not certify this routing change. The AI report's
later demo-machine and media-provenance confirmations supersede its earlier
pending statements, but concurrent runtime capacity remains unverified.

See `sprint1-vision-license-inventory.md` for upstream source declarations and
remaining artifact review. Existing user changes, including the streaming
service logic and untracked LAN launchers/configuration, were preserved.
The only correction within the existing streaming-service edit replaces two
print calls with debug-only Flutter logging to satisfy analysis.

## Docker follow-up - 2026-11-05

Docker installation and WSL setup are now complete. Local Compose server
verification passed; see [the Docker report](sprint1-docker-livekit-verification-2026-11-05.md).
Earlier statements that Docker is unavailable are historical. Physical phone,
concurrent subscriber and coordinated media-shutdown tests now pass; fault
injection and full model-capacity testing remain open.
