
# VISIONASSIST — Self-Hosted LiveKit

## 1. Purpose

This folder contains the local development configuration for the VISIONASSIST self-hosted LiveKit media server.

LiveKit transports real-time camera video from the Flutter Android application to authorized subscribers using WebRTC.

Ownership:
- Member 1: LiveKit infrastructure, Flutter camera publishing, and React dashboard.
- Member 2: Python vision-worker subscriber.
- Member 3: Backend sessions, authorization, and LiveKit credentials.

The authoritative architecture is documented in:
`docs/contracts/STREAMING_CONTRACT.md`

## 2. Prerequisites

- Docker Desktop with Docker Compose
- Flutter and Android SDK
- An Android device with USB debugging enabled
- LiveKit CLI for local development testing
- A trusted local Wi-Fi network

The phone and development computer must be able to reach the same LiveKit server.

## 3. Configuration

The folder contains:

- `compose.yaml` — Docker Compose configuration
- `.env.example` — Safe configuration template
- `.env` — Private local configuration, excluded from Git
- `.gitignore` — Prevents committing local credentials
- `README.md` — Setup and testing instructions

For initial setup, copy `.env.example` to `.env` and configure the required variables.

Do not overwrite an existing `.env` containing valid development configuration.

`LIVEKIT_NODE_IP` must match the computer's current reachable LAN IPv4 address.

Find the address on Windows using:

    ipconfig

Use the IPv4 address of the active Wi-Fi or Ethernet adapter, not a VMware, WSL, or disconnected adapter.

Do not commit real LiveKit API keys, secrets, or tokens.

## 4. Starting LiveKit

From the repository root:

    cd infra/livekit
    docker compose config --quiet
    docker compose up -d
    docker compose ps

Stop the server:

    docker compose stop livekit

Restart an already-created server:

    docker compose start livekit

View recent logs:

    docker compose logs --tail=50 livekit

If the configured node IP changes, update `.env` and recreate the container:

    docker compose up -d --force-recreate

## 5. Development Networking

The Docker setup exposes:

| Port | Protocol | Purpose |
|------|----------|---------|
| 7880 | TCP | LiveKit signaling and HTTP endpoint |
| 7881 | TCP | WebRTC TCP fallback |
| 7882 | UDP | WebRTC media traffic |

For local testing, open the following address from the Android phone's browser:

    http://<laptop-lan-ip>:7880

The expected response is `OK`.

The Flutter development application uses:

    ws://<laptop-lan-ip>:7880

A successful HTTP response verifies signaling reachability, but does not by itself prove that WebRTC media can connect.

Only permit the required traffic on trusted development networks.

The current local configuration is not a complete public production deployment. Production use requires secure WSS/HTTPS signaling, TLS configuration, and an appropriate NAT/TURN strategy.

## 6. Running Flutter

From the repository root:

    cd mobile

Example PowerShell command:

    $ip = Read-Host "Enter laptop LAN IPv4"
    flutter run -d RRCW903FLBY --dart-define="LIVEKIT_URL=ws://${ip}:7880"

The Android device ID is a development example. Use `flutter devices` to determine the connected device ID.

The local insecure WebSocket configuration is intended for development only.

## 7. Development Publisher Tokens

During local testing, a short-lived token can be generated using the LiveKit CLI on the development computer.

Load the local LiveKit credentials into the terminal environment without displaying or logging them.

Then run:

    lk token create --join --room visionassist-sprint1-test --identity android-a34-test --allow-source camera --valid-for 30m --token-only

The room and identity above are for the local prototype only.

The Flutter Camera Session screen temporarily accepts the publisher token for development testing.

Never place signing credentials in Flutter source code, React source code, or committed configuration files.

The production integration must obtain authorized publisher tokens from Member 3's FastAPI session API.

## 8. Required Session Naming Contract

The final implementation must follow the full UUID naming convention from the streaming contract:

Room:

    visionassist_<full_session_uuid>

Camera publisher:

    camera_<full_session_uuid>

Python vision worker:

    vision_<full_session_uuid>

Dashboard viewer:

    dashboard_<session_uuid>_<unique_viewer_suffix>

The session UUID is created by Member 3's backend.

Member 1 must not independently generate competing session IDs.

The current fixed-name development room is not the production session naming convention.

## 9. Camera Publishing

The Flutter implementation:

1. Requests Android camera permission.
2. Connects to LiveKit using an authorized token.
3. Selects the phone's rear camera.
4. Publishes a camera video track.
5. Displays a local camera preview.
6. Displays connection and error states.
7. Supports Start and Stop operations.
8. Releases camera resources when streaming stops or the Camera Session screen closes.
9. Handles temporary WebRTC reconnection events.

The app does not generate LiveKit signing credentials.

## 10. Local Streaming Verification

The following local tests have been performed successfully:

| Test | Result |
|------|--------|
| Docker LiveKit server starts | Passed |
| Android phone reaches LiveKit over LAN | Passed |
| Phone publishes a camera video track | Passed |
| Server recognizes the camera publisher | Passed |
| LiveKit CLI subscribes to the camera track | Passed |
| LiveKit Meet displays real phone video | Passed |
| Multiple Start/Stop cycles | Passed |
| Denied camera permission produces an error | Passed |
| Unavailable server produces an error | Passed |
| New connection succeeds after server restart | Passed |
| Leaving Camera Session disconnects the publisher | Passed |
| Wi-Fi interruption triggers reconnection | Passed |
| Camera publishing resumes after Wi-Fi recovery | Passed |
| Flutter analyzer and existing unit tests | Passed |

The observed development camera track used VP8 video at 1280 × 720, with simulcast quality layers.

These results verify the local prototype. They do not imply that backend, Python worker, and React dashboard integration has passed.

## 11. Verifying an Active Publisher

While the phone camera is streaming, use the LiveKit CLI with the configured local server credentials:

    lk room participants get --room visionassist-sprint1-test android-a34-test

Confirm:
- Participant state is `ACTIVE`.
- `isPublisher` is true.
- The published track has `type: VIDEO`.
- The track source is `CAMERA`.

After stopping the camera or leaving Camera Session, the participant should no longer exist in the room.

For browser viewing, use LiveKit Meet with an authorized temporary viewer token and the appropriate local server URL.

Tokens must not be included in screenshots or reports.

## 12. Integration Work Still Requiring Verification

The following work depends on the approved integration with other members:

- Member 3 creates backend sessions and returns scoped publisher credentials.
- Member 3 supplies authorized viewer tokens.
- Member 2 receives trusted worker credentials and subscribes using the Python RTC SDK.
- The React dashboard subscribes to actual video using an authorized viewer token.
- Python vision processing and React viewing work simultaneously.
- The backend session UUID and participant identities follow the streaming contract.
- Backend session stop coordinates worker and camera termination.
- Unauthorized viewers cannot access other sessions.
- Required end-to-end Sprint 1 tests pass.

These items must not be reported as completed based only on local LiveKit Meet testing.

## 13. Troubleshooting

### Camera shows Failed

Check:
- Camera permission
- Correct LiveKit server URL
- Current laptop LAN IP
- Whether Docker is running
- Whether the development token is valid and unexpired

Inspect server logs:

    docker compose logs --tail=50 livekit

### LiveKit returns HTTP 401

Possible causes:
- Expired token
- Invalid token signature
- Incomplete or corrupted token
- Token generated using credentials that do not match the server

Do not expose token values or signing secrets while troubleshooting.

### HTTP endpoint returns OK but camera cannot stream

Check:
- The server's advertised node IP
- WebRTC media connectivity
- Firewall rules
- TCP/UDP port availability

### Flutter cannot find the phone

Check the device with:

    flutter devices

Also verify USB debugging and Android authorization.

## 14. Security and Review

- Real credentials remain in the ignored `.env` file.
- `.env.example` must contain only safe placeholders.
- Tokens are short-lived and scoped to authorized sessions.
- Never commit or log tokens and signing secrets.
- Do not expose the development LiveKit server publicly.
- Member 3 must review token and authorization integration.
- Member 2 must verify Python subscriber compatibility.
- Changes to shared streaming conventions require team coordination.

This README documents the local Sprint 1 prototype and its tested behavior. Full system acceptance depends on the remaining integration checks.
