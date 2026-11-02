# Flutter mobile application
Owned by Member 1. Initialize Flutter project during M1-W1-T1. Phone publishes WebRTC video and captures questions, then plays authorized spoken responses. Accessibility is mandatory.



## Overview

VISIONASSIST is an assistive Android application designed to help visually impaired users understand their surroundings.

The mobile application is developed using Flutter and Dart.

This initial version provides the application foundation, navigation, shared theme, backend configuration, and placeholder screens.

Camera streaming and voice processing are not yet implemented.

## Technologies

- Flutter and Dart
- flutter_riverpod — State management
- dio — HTTP communication
- permission_handler — Android permissions

## Project Structure

The Flutter application is organized into the following directories:

- `lib/app/` — Application theme and shared setup
- `lib/config/` — Environment and backend configuration
- `lib/models/` — Data models
- `lib/services/` — API communication
- `lib/state/` — Application state
- `lib/screens/` — Application screens
- `lib/widgets/` — Reusable interface components
- `lib/accessibility/` — Accessibility-related utilities

## Available Screens

### Home

Displays the VISIONASSIST introduction, camera navigation button, voice question navigation, and connection status.

### Camera Session

Placeholder screen for future camera streaming functionality.

### Voice Question

Placeholder screen for future voice recording and question processing.

### Settings

Placeholder screen for application preferences and accessibility settings.

## Requirements

Before running the application, install:

- Flutter SDK
- Android Studio and Android SDK
- VS Code or Android Studio
- Android emulator or physical Android device

## Installation

From the repository root:

```bash
cd mobile
flutter pub get
```

## Running the Application

Connect an Android device or start an Android emulator.

Check available devices:

```bash
flutter devices
```

Run the application:

```bash
flutter run
```

## Backend Configuration

The backend URL is configured through `AppConfig` using Flutter environment variables.

Example:

```bash
flutter run --dart-define=BACKEND_BASE_URL=http://YOUR_BACKEND_IP:8000
```

Replace `YOUR_BACKEND_IP` with the actual backend address provided by the team.

The application can also receive an environment name:

```bash
flutter run --dart-define=APP_ENV=development
```

The application currently displays "Not connected" because backend connectivity has not yet been implemented or verified.

## Android Permissions

The Android manifest declares the following permissions:

- CAMERA
- RECORD_AUDIO
- INTERNET

Camera and microphone runtime permission handling will be implemented with the corresponding features.

## Testing

Run static analysis:

```bash
flutter analyze
```

Run automated tests:

```bash
flutter test
```

## Building the Android APK

Build a debug APK:

```bash
flutter build apk --debug
```

The generated APK is located at:

`build/app/outputs/flutter-apk/app-debug.apk`

## Current Limitations

- Camera streaming is not implemented.
- Voice recording and processing are not implemented.
- Backend connectivity has not been verified.
- LiveKit integration will be implemented in a later task.
- Screens currently display placeholder states where functionality is unavailable.

## Development Workflow

Development takes place on feature branches created from `develop`.

Changes are reviewed through pull requests before being merged into `develop`.

## Task

M1-W1-T1 — Initialize and Structure Flutter Android Application
