
# M1-W1-T2 — LiveKit Camera Publishing and Testing

## 1. Project Information

Project: VISIONASSIST

Task: M1-W1-T2 — Establish LiveKit Server and Publish Phone Camera Video

Owner: Member 1 — Mobile, Streaming & Dashboard

Purpose: Document the self-hosted LiveKit setup, Android camera publishing, real-device testing, and remaining team integration requirements.

## 2. Development Environment

| Component | Version / Details |
|---|---|
| Flutter | 3.47.8 |
| Dart | 3.13.7 |
| Android device | Samsung Galaxy A34 (SM-A346E) |
| Android version | Android 15 (API 35) |
| LiveKit server | v1.13.11 |
| Flutter LiveKit client | 2.13.2 |
| Container platform | Docker Desktop |
| Streaming protocol | WebRTC |
| Video codec observed | VP8 |

Dependency versions are pinned in the Flutter project.

## 3. Implementation

The following features were implemented:

- Self-hosted LiveKit server using Docker Compose.
- Local network configuration for LiveKit.
- Android camera permission handling.
- Flutter integration with the LiveKit client SDK.
- Rear-camera video publication.
- Live camera preview inside Camera Session.
- Connection states: Disconnected, Connecting, Connected, Reconnecting, and Failed.
- Riverpod streaming controller.
- Start and Stop Camera functionality.
- LiveKit room event listeners for reconnection.
- Camera cleanup when streaming stops or the user leaves Camera Session.
- Temporary development publisher-token entry.
- Error handling for denied camera permission and unavailable server.

## 4. LiveKit Network Configuration

The development server uses these ports:

| Port | Protocol | Purpose |
|---|---|---|
| 7880 | TCP | LiveKit signaling |
| 7881 | TCP | WebRTC TCP fallback |
| 7882 | UDP | WebRTC media |

The Android phone and laptop were connected over the local network.

The LiveKit endpoint was successfully opened in the phone's browser and returned `OK`.

The development server URL is supplied to Flutter using `LIVEKIT_URL`.

Private credentials are stored in an ignored `.env` file and must not be committed.

## 5. Camera Publishing Verification

The Samsung Galaxy A34 successfully connected to the self-hosted LiveKit room and published a rear-camera video track.

The LiveKit CLI confirmed:

- Participant state: ACTIVE
- Participant publisher status: true
- Track type: VIDEO
- Track source: CAMERA
- Video resolution: 1280 × 720
- Video codec: VP8
- Simulcast layers: 320 × 180, 640 × 360, 1280 × 720

The development room and identity used during testing were:

- Room: `visionassist-sprint1-test`
- Camera participant: `android-a34-test`

These are development-only identifiers. Final session identifiers must follow the team's streaming contract and be supplied through Member 3's backend.

## 6. Independent Subscriber Verification

A separate desktop LiveKit CLI participant successfully subscribed to the Android camera track.

LiveKit Meet was also used on the laptop to view the actual video published by the phone.

Moving the phone changed the displayed video in real time.

Result: PASS

This verifies real video delivery to an independent development subscriber. It does not replace the required Python worker and React dashboard integration tests.

## 7. Reliability Test Results

| Test | Observed result | Status |
|---|---|---|
| Connect Android camera | Status Connected and preview displayed | PASS |
| Publish camera track | Server confirmed VIDEO / CAMERA | PASS |
| Browser video reception | LiveKit Meet displayed moving video | PASS |
| Repeated Start/Stop | Camera started and stopped successfully | PASS |
| Retain token between Start/Stop | Token remained while staying on screen | PASS |
| Deny camera permission | Failed with meaningful permission error | PASS |
| Restore camera permission | Camera connected successfully with valid token | PASS |
| Stop LiveKit server | Connecting changed to Failed with error | PASS |
| Restore LiveKit server | New camera session connected | PASS |
| Leave Camera Session using Back | Phone participant removed from LiveKit | PASS |
| Temporarily disable Wi-Fi | App displayed Reconnecting | PASS |
| Restore Wi-Fi | Status returned to Connected and preview resumed | PASS |
| Verify camera after reconnection | Server reported ACTIVE camera publisher | PASS |
| Flutter analyzer | No issues found | PASS |
| Flutter automated tests | 2 tests passed | PASS |

## 8. Problems Encountered

### Problem 1: Incorrect local IP address

The Flutter client was launched using the wrong network address.

Solution: Verified the active Wi-Fi IPv4 address using `ipconfig` and used the same reachable address for LiveKit signaling.

### Problem 2: Invalid or expired development tokens

LiveKit rejected several token attempts with HTTP 401 errors.

Solution: Generated fresh short-lived tokens using the correct server credentials.

During development, transferring a long token through a single ADB input command was unreliable. Sending it in smaller pieces allowed the application to connect successfully.

### Problem 3: Token field reset

The development publisher-token field became empty after certain streaming transitions.

Solution: Kept the input widget mounted with `Visibility(maintainState: true)` and retained the token controller while Camera Session remained open.

The token is cleared when the screen is disposed.

### Problem 4: Insufficient Android storage

An APK installation failed because the Samsung device lacked sufficient free space.

Solution: Freed device storage and successfully reinstalled the application.

## 9. Security Considerations

- LiveKit server signing credentials must never be included in Flutter or React code.
- Real credentials are kept in the ignored `.env` file.
- Temporary development tokens must not be committed or included in screenshots.
- The current manual token entry is for development testing only.
- Member 3 is responsible for issuing authorized, scoped production tokens.
- Room names and participant identities must follow the approved streaming contract.
- The current local WebSocket configuration is not a production TLS deployment.

## 10. Outstanding Integration Checks

The following requirements have not yet been demonstrated:

- FastAPI session creation with a backend-generated session UUID.
- Backend-issued publisher and viewer tokens.
- Python vision worker receiving actual camera frames.
- React dashboard subscribing to the live camera track.
- Python worker and React dashboard subscribing simultaneously.
- Backend-coordinated session termination.
- Authorization testing for viewers attempting to access another session.
- Final integration sign-off by the relevant team members.

These checks require coordination with Members 2 and 3 and further integration work.

## 11. Conclusion

The local Task 2 implementation successfully establishes self-hosted LiveKit streaming, publishes real Android camera video, supports an independent subscriber, and handles the tested connection and camera lifecycle scenarios.

The local streaming prototype is ready for team code review.

Full Sprint 1 integration acceptance remains pending until backend, Python vision-worker, and React dashboard requirements are verified.
