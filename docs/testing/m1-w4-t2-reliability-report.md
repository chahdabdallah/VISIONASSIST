# Member 1, Sprint 4, Task 2: Connectivity and recovery

## Implemented behavior checked in code

- The mobile lifecycle controller owns start/stop/reconnect transitions and guards overlapping starts/stops, preserving a single backend session during LiveKit recovery.
- The home screen now reflects streaming, reconnecting/connecting, error, and disconnected states instead of a fixed disconnected message.
- The question screen keeps the live camera preview visible while processing and exposes processing changes without announcing every recording timer tick.
- Dashboard viewer teardown removes room listeners, detaches the video element, and closes the room on explicit disconnect, identity change, and unmount.
- Dashboard protected query results are cleared when the selected session/token changes or the user forgets the session.

## Automated verification

The mobile lifecycle suite covers repeated start/stop, start failure, stop during creation, reconnect, intentional stop, and retrying a failed backend stop. Dashboard viewer tests cover authorization, invalid IDs, denial, and explicit disconnect. Verification passed: 21 Flutter tests with clean analysis; 31 dashboard tests, lint, and production build passed.

## Device acceptance still required

Not run here: disable/re-enable Wi-Fi during streaming, background/foreground the app, deny/revoke camera permission, stop/resume camera, stop the full session, and verify a new session/viewer works. Verify no stale dashboard video remains after disconnect. This report does not claim real-device acceptance.
