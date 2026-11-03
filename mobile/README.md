# VISIONASSIST — Flutter Android Application

VISIONASSIST is an accessible Android application designed to help blind and visually impaired users understand their surroundings through computer vision and voice interaction.

The mobile application is developed using **Flutter and Dart** and is maintained by **Member 1 — Mobile, Streaming & Dashboard**.

## 1. Overview

The Sprint 1 mobile application provides:

- A structured Flutter Android application.
- A shared application theme and reusable UI components.
- Navigation between Home, Camera Session, Voice Question and Settings screens.
- Configuration for the FastAPI backend and LiveKit server.
- A centralized Dio HTTP client.
- Riverpod state management.
- Real rear-camera video publishing through self-hosted LiveKit using WebRTC.
- Camera preview, connection states and Start/Stop controls.
- Android camera permission handling.
- Clearly labeled placeholders for features planned for later sprints.

Real Android camera publishing was demonstrated by Member 1 on a physical device.

Voice-question recording, AI answer playback and the complete backend-authorized session lifecycle are not yet implemented in the mobile application.

## 2. Technology Stack

| Technology | Purpose |
|---|---|
| Flutter | Android user interface |
| Dart | Application programming language |
| flutter_riverpod | State management |
| dio | HTTP communication with FastAPI |
| permission_handler | Android runtime permissions |
| livekit_client | WebRTC camera publication and LiveKit connection |
| Self-hosted LiveKit | Real-time media streaming |
| Gradle / Android SDK | Android build tooling |

The tested Flutter environment and dependency versions are documented in `../docs/testing/m1-w1-streaming-compatibility.md` and `../docs/testing/m1-w1-t2-livekit-publishing.md`.

The dependency lockfile is `pubspec.lock`.

## 3. Project Structure

```text
mobile/
├── android/
├── lib/
│   ├── accessibility/
│   ├── app/
│   │   └── app_theme.dart
│   ├── config/
│   │   └── app_config.dart
│   ├── models/
│   ├── screens/
│   │   ├── home_screen.dart
│   │   ├── camera_session_screen.dart
│   │   ├── voice_question_screen.dart
│   │   └── settings_screen.dart
│   ├── services/
│   │   ├── api_client.dart
│   │   └── streaming/
│   │       └── livekit_streaming_service.dart
│   ├── state/
│   │   └── streaming_controller.dart
│   ├── widgets/
│   │   ├── primary_button.dart
│   │   ├── connection_indicator.dart
│   │   └── error_display.dart
│   └── main.dart
├── test/
│   └── widget_test.dart
├── pubspec.yaml
├── pubspec.lock
└── README.md
```

The `models/` and `accessibility/` directories are reserved for later functionality.

### Main Components

**AppTheme**

Defines shared colors, typography and button styles for the mobile application.

**AppConfig**

Centralizes backend and LiveKit configuration using Dart environment variables.

**ApiClient**

Provides a shared Dio HTTP client with connection timeouts and consistent network-error handling.

**LiveKitStreamingService**

Manages camera permission requests, LiveKit connection, rear-camera publication, streaming events and resource cleanup.

**StreamingController**

Uses Riverpod to manage streaming state and expose updates to Flutter screens.

## 4. Application Screens

### Home Screen

Displays:

- VISIONASSIST application name.
- Your Visual Assistant.
- Describe your surroundings through voice.
- Start Camera button.
- Not connected indicator.
- Voice Question navigation.
- Settings navigation.

### Camera Session

Implements the Sprint 1 development camera-publishing workflow.

Features include:

- Temporary development publisher-token input.
- Android camera permission request.
- LiveKit server connection.
- Rear-camera video publishing.
- Local camera preview.
- Start Camera and Stop Camera buttons.
- Connection-state display.
- Error messages for connection and permission failures.
- Cleanup when the stream stops or the user leaves the screen.

Supported streaming states:

- Disconnected
- Connecting
- Connected
- Reconnecting
- Failed

The application prevents duplicate Start operations and handles the tested connection/reconnection scenarios.

### Voice Question

Contains a clearly labeled placeholder for future microphone recording, voice-question upload, AI answer retrieval and spoken response playback.

### Settings

Contains placeholders for future language and accessibility preferences.

## 5. Development Requirements

Install:

- Flutter SDK.
- Dart SDK (included with Flutter).
- Android Studio and Android SDK.
- VS Code or Android Studio.
- An Android emulator or physical Android device.

For live camera streaming, a reachable self-hosted LiveKit server and a valid development publisher token are also required.

## 6. Installation

Open a terminal at the repository root:

```bash
cd mobile
flutter pub get
```

Verify the Flutter environment:

```bash
flutter doctor -v
```

List available devices:

```bash
flutter devices
```

## 7. Application Configuration

The mobile application uses `AppConfig` to read environment settings.

| Variable | Purpose |
|---|---|
| `BACKEND_BASE_URL` | FastAPI backend address |
| `LIVEKIT_URL` | LiveKit WebSocket signaling address |
| `APP_ENV` | Application environment |

Example development launch:

```bash
flutter run --dart-define=BACKEND_BASE_URL=http://YOUR_BACKEND_IP:8000 --dart-define=LIVEKIT_URL=ws://YOUR_LIVEKIT_HOST:7880 --dart-define=APP_ENV=development
```

Replace the example hosts with the actual reachable development addresses.

When running on a physical Android phone, `localhost` refers to the phone itself, not the development computer.

**Security:** Do not place LiveKit API signing secrets, database passwords or other server credentials in Flutter environment variables, source code or application assets.

## 8. LiveKit Camera Publishing

The Sprint 1 video architecture is:

```text
Android Rear Camera
        |
        v
Flutter LiveKitStreamingService
        |
        | WebRTC video publishing
        v
Self-Hosted LiveKit Server
        |
        +----> Authorized test subscriber
        |
        +----> Python Vision Worker (integration pending)
        |
        +----> React Dashboard (integration pending)
```

LiveKit transports media. FastAPI owns application sessions, authorization and production credential issuance.

### Development Publishing Procedure

1. Start the self-hosted LiveKit server.
2. Ensure the Android phone can reach the server through the development network.
3. Obtain a valid short-lived development publisher token from a trusted server-side source.
4. Launch Flutter with the correct `LIVEKIT_URL`.
5. Open Camera Session.
6. Enter the development publisher token.
7. Select Start Camera.
8. Grant camera permission when requested.
9. Verify the Connected state and camera preview.
10. Confirm an authorized subscriber receives the video.
11. Select Stop Camera and verify publication ends.

Development tokens are entered manually in Sprint 1.

Future backend integration will replace this temporary approach with authorized session creation and credential delivery through Member 3's FastAPI backend.

The development setup is documented in:

- `../infra/livekit/README.md`
- `../docs/testing/m1-w1-t2-livekit-publishing.md`
- `../docs/contracts/STREAMING_CONTRACT.md`

## 9. Android Permissions

The Android manifest declares:

- `CAMERA`
- `RECORD_AUDIO`
- `INTERNET`

Camera permission is requested at runtime before starting video publication.

If permission is denied, the application displays an error rather than proceeding with camera publishing.

Microphone runtime permission handling belongs to the future voice-question recording feature.

The current LiveKit implementation publishes camera video and does not continuously publish microphone audio.

## 10. Testing

### Static Analysis

```bash
flutter analyze
```

### Automated Tests

```bash
flutter test
```

### Android Debug Build

```bash
flutter build apk --debug
```

Generated APK:

```text
build/app/outputs/flutter-apk/app-debug.apk
```

### Physical Android Device

```bash
flutter devices
flutter run
```

### Recorded Sprint 1 Results

Member 1 documented testing on a **Samsung Galaxy A34 running Android 15**.

The recorded results include:

- Successful Android application installation and launch.
- Working navigation between the initial screens.
- Successful Flutter static analysis.
- Successful Flutter widget tests.
- Successful debug APK build.
- Real rear-camera publication to LiveKit.
- Independent subscriber receiving changing live video.
- Camera permission denial and recovery.
- Start/Stop operation and cleanup.
- Connection failure handling.
- Wi-Fi interruption and successful reconnection.

The streaming report records LiveKit server v1.13.11, Flutter LiveKit client 2.13.2 and an observed VP8 camera stream at 1280 × 720.

These are Member 1's recorded test results, not a new test execution against the final combined integration branch.

See the detailed evidence under `../docs/testing/`.

## 11. Current Limitations

- Backend-authorized session creation and automatic publisher-token delivery are not yet integrated into the mobile application.
- Camera publishing currently uses manually entered, short-lived development credentials.
- Real Python vision-worker subscription to the phone camera has not yet been verified in the combined system.
- React dashboard subscription and simultaneous multi-subscriber integration remain pending.
- Voice-question recording, audio submission and spoken AI-answer playback are not yet implemented.
- Full English/French language selection and accessibility settings are planned for later tasks.
- The development LiveKit setup is not a production TLS/TURN deployment.
- The complete cross-member streaming acceptance test and formal contract sign-off remain pending.

These limitations do not mean the Flutter foundation or Member 1's isolated LiveKit publishing demonstration failed.

## 12. Development Workflow

The repository uses:

- `main` for stable demonstration releases.
- `develop` for shared team integration.
- Feature branches for individual development tasks.
- Integration branches for combining and verifying cross-member work.

All changes should be reviewed through pull requests before being merged into `develop`.

Shared API, database and streaming contract changes require coordination with the affected members.

## 13. Sprint 1 Tasks

**M1-W1-T1 — Issue #2**

Initialize and structure the Flutter Android application.

**M1-W1-T2 — Issue #3**

Establish self-hosted LiveKit and implement real Android rear-camera publishing.

**M1-W1-T3 — Issue #4**

Create the React dashboard foundation, maintained separately under `dashboard/`.

## 14. Sprint 2 Handoff

The Flutter foundation and development LiveKit publisher are ready for continued integration.

The next mobile/backend integration work includes:

- Calling Member 3's authorized session APIs.
- Obtaining session-specific publisher credentials automatically.
- Using the shared backend session UUID and LiveKit room convention.
- Integrating voice-question recording and audio submission.
- Connecting dashboard viewing and Python vision processing to the same authorized session.
- Verifying complete start, stop and failure handling across components.

These items must be verified before claiming full end-to-end application functionality.