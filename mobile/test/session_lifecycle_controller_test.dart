import 'dart:async'; // Provides Completer for simulating delayed backend and LiveKit operations.

import 'package:flutter_riverpod/flutter_riverpod.dart'; // Creates isolated Riverpod containers.
import 'package:flutter_test/flutter_test.dart'; // Provides Flutter testing functions.
import 'package:livekit_client/livekit_client.dart'; // Provides LiveKit track types.
import 'package:visionassist/models/streaming_session.dart'; // Imports the production session model.
import 'package:visionassist/services/api/session_api_service.dart'; // Imports the session API service.
import 'package:visionassist/services/api_client.dart'; // Provides the API client dependency.
import 'package:visionassist/services/streaming/livekit_streaming_service.dart'; // Imports the LiveKit service.
import 'package:visionassist/state/backend_auth_controller.dart'; // Imports backend authentication state.
import 'package:visionassist/state/session_lifecycle_controller.dart'; // Imports the controller being tested.

// Defines a fixed UUID used by all simulated sessions.
const _sessionId = '2a32ffca-ec45-4dc0-a954-d480105364d1';

// Creates a simulated session returned by FastAPI.
StreamingSession _sessionFixture() {
  return StreamingSession(
    sessionId: _sessionId, // Supplies the test session ID.
    roomName: 'visionassist_$_sessionId', // Supplies the expected LiveKit room.
    participantIdentity:
        'camera_$_sessionId', // Supplies the camera participant identity.
    livekitUrl: 'ws://127.0.0.1:7880', // Supplies a dummy LiveKit address.
    publisherToken: 'mock-publisher-token', // Supplies a fake publisher token.
    tokenExpiresAt: DateTime.now().toUtc().add(
      const Duration(minutes: 5), // Makes the token valid for five minutes.
    ),
  );
}

// Represents a video track without accessing a physical camera.
class _FakeCameraTrack implements LocalVideoTrack {
  @override // Implements the unused LiveKit interface methods dynamically.
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

// Simulates LiveKit camera publishing and cleanup.
class _FakeLiveKitService extends LiveKitStreamingService {
  int startCount = 0; // Counts camera startup attempts.
  int stopCount = 0; // Counts camera shutdown attempts.
  String?
  startFailureMessage; // Allows tests to model a camera startup failure.

  Completer<void>? pendingStop; // Allows a camera Stop operation to be delayed.
  Completer<void>?
  pendingStopRequested; // Notifies tests when camera Stop begins.

  final LocalVideoTrack _testTrack =
      _FakeCameraTrack(); // Creates a fake video track.

  @override // Replaces the real camera-track getter.
  LocalVideoTrack? get cameraTrack =>
      status == StreamingStatus.connected ? _testTrack : null; // Returns a track only when connected.

  @override // Replaces actual LiveKit connection and camera startup.
  Future<void> start({required String serverUrl, required String token}) async {
    startCount++; // Records the startup attempt.
    if (startFailureMessage != null) {
      status = StreamingStatus.failed; // Simulates LiveKit startup failure.
      errorMessage = startFailureMessage; // Supplies the user-facing cause.
      onStateChanged?.call(); // Notifies the lifecycle controller.
      return; // Prevents camera publication.
    }
    status = StreamingStatus.connected; // Simulates successful publication.
    onStateChanged?.call(); // Notifies the lifecycle controller.
  }

  @override // Replaces actual camera and LiveKit cleanup.
  Future<void> stop() async {
    stopCount++; // Records the cleanup attempt.

    if (pendingStopRequested != null && !pendingStopRequested!.isCompleted) {
      pendingStopRequested!
          .complete(); // Notifies the test that Stop has started.
    }

    if (pendingStop != null) {
      await pendingStop!
          .future; // Waits for the test to release the Stop operation.
    }

    status =
        StreamingStatus.disconnected; // Simulates successful disconnection.
    onStateChanged?.call(); // Notifies the lifecycle controller.
  }

  // Simulates a temporary network interruption.
  void simulateReconnecting() {
    status = StreamingStatus.reconnecting; // Changes the LiveKit state.
    onStateChanged?.call(); // Notifies the controller.
  }

  // Simulates successful network recovery.
  void simulateReconnected() {
    status = StreamingStatus.connected; // Restores the connected state.
    onStateChanged?.call(); // Notifies the controller.
  }

  // Simulates LiveKit reporting a reconnecting room as Connecting.
  void simulateConnecting() {
    status = StreamingStatus.connecting; // Reports the intermediate SDK state.
    onStateChanged?.call(); // Notifies the controller.
  }
}

// Simulates Member 3's FastAPI session endpoints.
class _FakeSessionApiService extends SessionApiService {
  _FakeSessionApiService()
    : super(
        ApiClient(),
      ); // Initializes the parent service with an unused client.

  int createCount = 0; // Counts session creation requests.
  int stopCount = 0; // Counts session termination requests.
  int statusCount = 0; // Counts session status requests.

  bool failCreation = false; // Controls simulated session creation failures.
  bool failStop = false; // Controls simulated termination failures.

  String stopResponse = 'stopped'; // Defines the default backend Stop response.
  String statusResponse =
      'created'; // Defines the default backend session status.
  final List<String> queuedStatusResponses =
      []; // Allows tests to model a changing backend lifecycle state.

  Completer<StreamingSession>?
  pendingCreation; // Allows session creation to be delayed.
  Completer<Map<String, dynamic>>?
  pendingStatus; // Allows status responses to be delayed.
  Completer<void>?
  pendingStatusRequested; // Signals when a status request arrives.

  @override // Replaces the real FastAPI session creation request.
  Future<StreamingSession> createSession({
    required String accessToken,
    String language = 'en',
  }) async {
    createCount++; // Counts the creation request.

    if (failCreation) {
      throw const SessionApiException(
        'Backend unavailable.', // Simulates a server failure.
      );
    }

    if (pendingCreation != null) {
      return pendingCreation!
          .future; // Waits for the simulated backend response.
    }

    return _sessionFixture(); // Returns a valid simulated session.
  }

  @override // Replaces the real FastAPI Stop request.
  Future<String> stopSession({
    required String sessionId,
    required String accessToken,
  }) async {
    stopCount++; // Counts the Stop request.

    if (failStop) {
      throw const SessionApiException(
        'Backend termination failed.', // Simulates a failed Stop request.
      );
    }

    return stopResponse; // Returns either stopping or stopped.
  }

  @override // Replaces the real FastAPI status request.
  Future<Map<String, dynamic>> getSessionStatus({
    required String sessionId,
    required String accessToken,
  }) async {
    statusCount++; // Counts the status request.

    if (pendingStatus != null) {
      if (pendingStatusRequested != null &&
          !pendingStatusRequested!.isCompleted) {
        pendingStatusRequested!
            .complete(); // Signals that the status request arrived.
      }

      return pendingStatus!
          .future; // Waits for the test to provide the response.
    }

    final status = queuedStatusResponses.isNotEmpty
        ? queuedStatusResponses.removeAt(0)
        : statusResponse; // Returns queued statuses before the default value.

    return {
      'session_id': sessionId, // Returns the requested session ID.
      'status': status, // Returns the configured backend status.
    };
  }
}

// Simulates an authenticated application user.
class _FakeAuthenticatedController extends BackendAuthController {
  @override // Replaces real authentication initialization.
  BackendAuthState build() {
    return BackendAuthState(
      status: BackendAuthStatus.signedIn, // Simulates a successful login.
      expiresAt: DateTime.now().toUtc().add(
        const Duration(minutes: 30), // Gives the login a future expiration.
      ),
    );
  }

  @override // Replaces access to the real backend token.
  String? get validAccessToken => 'mock-backend-access-token'; // Supplies a test-only token.
}

// Creates an isolated Riverpod environment for each test.
ProviderContainer _createTestContainer(
  _FakeSessionApiService api,
  _FakeLiveKitService livekit,
) {
  final container = ProviderContainer(
    overrides: [
      sessionApiServiceProvider.overrideWithValue(
        api, // Injects the fake FastAPI service.
      ),
      sessionLiveKitServiceProvider.overrideWithValue(
        livekit, // Injects the fake LiveKit service.
      ),
      backendAuthControllerProvider.overrideWith(
        _FakeAuthenticatedController.new, // Injects fake authentication.
      ),
    ],
  );

  addTearDown(
    container.dispose, // Releases provider resources after each test.
  );

  return container; // Returns the isolated container.
}

// Registers the nine lifecycle tests.
void main() {
  test(
    'Repeated Start creates only one session and camera publication',
    () async {
      final api = _FakeSessionApiService(); // Creates fake FastAPI.
      final livekit = _FakeLiveKitService(); // Creates fake LiveKit.
      final container = _createTestContainer(
        api,
        livekit,
      ); // Creates isolated dependencies.

      final controller = container.read(
        sessionLifecycleControllerProvider
            .notifier, // Retrieves the production controller.
      );

      await Future.wait([
        controller.startSession(), // Simulates the first Start tap.
        controller.startSession(), // Simulates the second Start tap.
        controller.startSession(), // Simulates the third Start tap.
      ]);

      await controller
          .startSession(); // Simulates another Start after streaming begins.

      expect(api.createCount, 1); // Requires only one backend session.
      expect(livekit.startCount, 1); // Requires only one camera publication.

      expect(
        container.read(sessionLifecycleControllerProvider).status,
        SessionLifecycleStatus.streaming, // Requires the Streaming state.
      );

      expect(
        container.read(sessionLifecycleControllerProvider).sessionId,
        _sessionId, // Checks the session ID.
      );
    },
  );

  test('Five Start and Stop cycles do not create duplicate sessions', () async {
    final api = _FakeSessionApiService(); // Creates fake FastAPI.
    final livekit = _FakeLiveKitService(); // Creates fake LiveKit.
    final container = _createTestContainer(
      api,
      livekit,
    ); // Creates the test environment.

    final controller = container.read(
      sessionLifecycleControllerProvider
          .notifier, // Retrieves the lifecycle controller.
    );

    for (var cycle = 0; cycle < 5; cycle++) {
      await controller.startSession(); // Starts a simulated session.

      expect(
        container.read(sessionLifecycleControllerProvider).status,
        SessionLifecycleStatus.streaming, // Checks Streaming.
      );

      await controller.stopSession(); // Stops the camera and backend session.

      expect(
        container.read(sessionLifecycleControllerProvider).status,
        SessionLifecycleStatus.stopped, // Checks Stopped.
      );

      expect(
        container.read(sessionLifecycleControllerProvider).sessionId,
        isNull, // Checks that the session was cleared.
      );
    }

    expect(api.createCount, 5); // Requires five session creations.
    expect(api.stopCount, 5); // Requires five backend Stop requests.
    expect(livekit.startCount, 5); // Requires five camera startups.
    expect(livekit.stopCount, 5); // Requires five camera shutdowns.
  });

  test('Backend creation failure never starts the camera', () async {
    final api = _FakeSessionApiService()
      ..failCreation = true; // Forces session creation to fail.

    final livekit = _FakeLiveKitService(); // Creates fake LiveKit.
    final container = _createTestContainer(
      api,
      livekit,
    ); // Creates isolated dependencies.

    final controller = container.read(
      sessionLifecycleControllerProvider.notifier, // Retrieves the controller.
    );

    await controller.startSession(); // Attempts session creation.

    expect(livekit.startCount, 0); // Ensures camera publication never starts.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.error, // Requires Error state.
    );

    expect(
      container.read(sessionLifecycleControllerProvider).sessionId,
      isNull, // Requires no active session.
    );
  });

  test(
    'Camera permission failure keeps the specific user-facing message',
    () async {
      final api = _FakeSessionApiService();
      final livekit = _FakeLiveKitService()
        ..startFailureMessage =
            'Camera permission is required to start streaming.';
      final container = _createTestContainer(api, livekit);
      final controller = container.read(
        sessionLifecycleControllerProvider.notifier,
      );

      await controller.startSession();

      final state = container.read(sessionLifecycleControllerProvider);
      expect(state.status, SessionLifecycleStatus.error);
      expect(
        state.errorMessage,
        'Camera permission is required to start streaming.',
      );
      expect(livekit.startCount, 1);
    },
  );

  test('Stop during session creation prevents camera publication', () async {
    final api = _FakeSessionApiService(); // Creates fake FastAPI.

    api.pendingCreation =
        Completer<StreamingSession>(); // Delays the backend response.

    final livekit = _FakeLiveKitService(); // Creates fake LiveKit.
    final container = _createTestContainer(
      api,
      livekit,
    ); // Creates the test environment.

    final controller = container.read(
      sessionLifecycleControllerProvider.notifier, // Retrieves the controller.
    );

    final starting = controller.startSession(); // Begins session creation.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.creatingSession, // Checks Creating Session.
    );

    final stopping = controller
        .stopSession(); // Requests Stop before creation finishes.

    api.pendingCreation!.complete(
      _sessionFixture(), // Simulates the backend returning the session.
    );

    await Future.wait([
      starting, // Waits for session creation.
      stopping, // Waits for session termination.
    ]);

    expect(livekit.startCount, 0); // Ensures the camera never starts.
    expect(api.stopCount, 1); // Ensures the new backend session is terminated.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.stopped, // Checks final Stopped state.
    );
  });

  test('LiveKit reconnection preserves the existing backend session', () async {
    final api = _FakeSessionApiService(); // Creates fake FastAPI.
    final livekit = _FakeLiveKitService(); // Creates fake LiveKit.
    final container = _createTestContainer(
      api,
      livekit,
    ); // Creates isolated dependencies.

    final controller = container.read(
      sessionLifecycleControllerProvider.notifier, // Retrieves the controller.
    );

    await controller.startSession(); // Starts the simulated stream.

    livekit.simulateReconnecting(); // Simulates temporary disconnection.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.reconnecting, // Checks Reconnecting.
    );

    livekit.simulateReconnected(); // Simulates successful recovery.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.streaming, // Checks restored Streaming state.
    );

    expect(api.createCount, 1); // Ensures no new backend session is created.
    expect(livekit.startCount, 1); // Ensures no duplicate camera publication.
  });

  test(
    'Reconnect in progress does not regress to initial Connecting state',
    () async {
      final api = _FakeSessionApiService();
      final livekit = _FakeLiveKitService();
      final container = _createTestContainer(api, livekit);
      final controller = container.read(
        sessionLifecycleControllerProvider.notifier,
      );

      await controller.startSession();
      livekit.simulateReconnecting();
      livekit.simulateConnecting();

      expect(
        container.read(sessionLifecycleControllerProvider).status,
        SessionLifecycleStatus.reconnecting,
      );
    },
  );

  test(
    'Stop Camera preserves the backend session and Resume reuses it',
    () async {
      final api = _FakeSessionApiService(); // Creates fake FastAPI.
      final livekit = _FakeLiveKitService(); // Creates fake LiveKit.
      final container = _createTestContainer(
        api,
        livekit,
      ); // Creates the test environment.

      final controller = container.read(
        sessionLifecycleControllerProvider
            .notifier, // Retrieves the controller.
      );

      await controller
          .startSession(); // Creates a backend session and starts the camera.

      await controller.stopCamera(); // Stops only the camera publication.

      expect(
        container.read(sessionLifecycleControllerProvider).status,
        SessionLifecycleStatus.stopped, // Checks the camera-only Stopped state.
      );

      expect(
        container.read(sessionLifecycleControllerProvider).sessionId,
        _sessionId, // Requires the backend session to remain available.
      );

      expect(api.createCount, 1); // Ensures no additional session was created.
      expect(
        api.stopCount,
        0,
      ); // Ensures the backend session was not terminated.
      expect(livekit.stopCount, 1); // Confirms local camera cleanup.

      await controller
          .resumeCamera(); // Restarts the camera within the existing session.

      expect(
        container.read(sessionLifecycleControllerProvider).status,
        SessionLifecycleStatus.streaming, // Requires Streaming after Resume.
      );

      expect(
        container.read(sessionLifecycleControllerProvider).sessionId,
        _sessionId, // Requires the original session ID.
      );

      expect(
        api.createCount,
        1,
      ); // Confirms Resume did not create another session.
      expect(api.stopCount, 0); // Confirms the backend session remains active.
      expect(livekit.startCount, 2); // Confirms the camera was started twice.
    },
  );

  test('Failed backend Stop preserves session ID for retry', () async {
    final api = _FakeSessionApiService()
      ..failStop = true; // Forces the first Stop request to fail.

    final livekit = _FakeLiveKitService(); // Creates fake LiveKit.
    final container = _createTestContainer(
      api,
      livekit,
    ); // Creates the test environment.

    final controller = container.read(
      sessionLifecycleControllerProvider.notifier, // Retrieves the controller.
    );

    await controller.startSession(); // Starts a simulated session.

    await controller.stopSession(); // Attempts backend termination.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.error, // Checks Error state.
    );

    expect(
      container.read(sessionLifecycleControllerProvider).sessionId,
      _sessionId, // Preserves the session ID for retry.
    );

    api.failStop = false; // Simulates the backend recovering.

    await controller.stopSession(); // Retries termination of the same session.

    expect(api.stopCount, 2); // Requires two Stop attempts.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.stopped, // Checks successful termination.
    );

    expect(
      container.read(sessionLifecycleControllerProvider).sessionId,
      isNull, // Checks that session information was cleared.
    );
  });

  test('Concurrent Stop Camera and Stop Session preserve Stopping until confirmation', () async {
    final api = _FakeSessionApiService()
      ..stopResponse =
          'stopping'; // Simulates asynchronous backend termination.

    final livekit = _FakeLiveKitService(); // Creates fake LiveKit.

    livekit.pendingStop = Completer<void>(); // Delays local camera cleanup.
    livekit.pendingStopRequested =
        Completer<void>(); // Detects when camera cleanup starts.

    final container = _createTestContainer(
      api,
      livekit,
    ); // Creates isolated dependencies.

    final controller = container.read(
      sessionLifecycleControllerProvider.notifier, // Retrieves the controller.
    );

    await controller.startSession(); // Starts a simulated session.

    await Future<void>.delayed(
      Duration.zero, // Allows the background status request to finish.
    );

    api.pendingStatus =
        Completer<
          Map<String, dynamic>
        >(); // Delays backend status confirmation.
    api.pendingStatusRequested =
        Completer<void>(); // Detects the backend status request.

    final cameraStopping = controller
        .stopCamera(); // Starts camera-only shutdown.

    await livekit.pendingStopRequested!.future.timeout(
      const Duration(
        seconds: 5,
      ), // Prevents the test from waiting indefinitely.
    );

    final sessionStopping = controller
        .stopSession(); // Requests full termination during camera cleanup.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus
          .stopping, // Requires Stopping during full termination.
    );

    livekit.pendingStop!.complete(); // Allows local camera cleanup to finish.

    await cameraStopping; // Waits for camera-only cleanup to finish.

    await api.pendingStatusRequested!.future.timeout(
      const Duration(seconds: 5), // Waits for backend termination confirmation.
    );

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.stopping, // Prevents premature Stopped state.
    );

    api.pendingStatus!.complete({
      'session_id': _sessionId, // Returns the same backend session ID.
      'status': 'stopped', // Confirms successful backend termination.
    });

    await sessionStopping; // Waits for full termination to finish.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.stopped, // Requires confirmed final state.
    );

    expect(
      container.read(sessionLifecycleControllerProvider).sessionId,
      isNull, // Requires successful session cleanup.
    );

    expect(api.stopCount, 1); // Ensures only one backend Stop request was sent.
  });

  test('Backend stopping response waits for stopped confirmation', () async {
    final api = _FakeSessionApiService()
      ..stopResponse = 'stopping'; // Simulates termination still in progress.

    final livekit = _FakeLiveKitService(); // Creates fake LiveKit.
    final container = _createTestContainer(
      api,
      livekit,
    ); // Creates the test environment.

    final controller = container.read(
      sessionLifecycleControllerProvider.notifier, // Retrieves the controller.
    );

    await controller.startSession(); // Starts a simulated session.

    await Future<void>.delayed(
      Duration.zero, // Allows background status requests to finish.
    );

    api.pendingStatus =
        Completer<Map<String, dynamic>>(); // Holds the backend status response.
    api.pendingStatusRequested =
        Completer<void>(); // Detects the next status request.

    final stopping = controller.stopSession(); // Begins session termination.

    await Future<void>.delayed(
      Duration.zero, // Allows the Stop operation to begin.
    );

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.stopping, // Requires Stopping before confirmation.
    );

    await api.pendingStatusRequested!.future.timeout(
      const Duration(seconds: 5), // Waits for the backend status check.
    );

    expect(api.stopCount, 1); // Requires one backend Stop request.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.stopping, // Prevents premature Stopped state.
    );

    api.pendingStatus!.complete({
      'session_id': _sessionId, // Returns the same session ID.
      'status': 'stopped', // Confirms final backend termination.
    });

    await stopping; // Waits for the complete termination operation.

    expect(
      container.read(sessionLifecycleControllerProvider).status,
      SessionLifecycleStatus.stopped, // Requires confirmed Stopped state.
    );

    expect(
      container.read(sessionLifecycleControllerProvider).sessionId,
      isNull, // Requires session credentials to be cleared.
    );
  });

  test(
    'Pending backend cleanup is retried through the idempotent Stop endpoint',
    () async {
      final api = _FakeSessionApiService()..stopResponse = 'stopping';
      final livekit = _FakeLiveKitService();
      final container = _createTestContainer(api, livekit);
      final controller = container.read(
        sessionLifecycleControllerProvider.notifier,
      );

      await controller.startSession();
      await Future<void>.delayed(
        Duration.zero,
      ); // Allows the normal post-start status refresh to complete.

      api.queuedStatusResponses.addAll([
        'stopping', // Models the first incomplete cleanup check.
        'stopped', // Models the backend after the idempotent retry.
      ]);

      await controller.stopSession();

      expect(
        api.stopCount,
        greaterThanOrEqualTo(2),
      ); // Requires the initial Stop and at least one cleanup retry.
      expect(
        api.statusCount,
        greaterThanOrEqualTo(2),
      ); // Confirms retry completion is verified through status.
      expect(
        container.read(sessionLifecycleControllerProvider).status,
        SessionLifecycleStatus.stopped,
      );
      expect(
        container.read(sessionLifecycleControllerProvider).sessionId,
        isNull,
      );
    },
  );
}
