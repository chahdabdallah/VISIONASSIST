import 'dart:async'; // Provides Future, Timer, and unawaited for asynchronous operations.

import 'package:flutter/foundation.dart'; // Provides debugPrint for safe diagnostics.
import 'package:flutter_riverpod/flutter_riverpod.dart'; // Provides Riverpod state management.
import 'package:livekit_client/livekit_client.dart'; // Provides the camera video-track type.

import '../models/streaming_session.dart'; // Imports validated backend-issued session details.
import '../services/api/session_api_service.dart'; // Imports the FastAPI session service.
import '../services/streaming/livekit_streaming_service.dart'; // Imports the existing LiveKit publisher.
import 'backend_auth_controller.dart'; // Imports backend authentication.

enum SessionLifecycleStatus {
  // Defines all application lifecycle states.
  idle, // No session has been started.
  creatingSession, // Flutter is requesting a new session from FastAPI.
  connecting, // Flutter is connecting to LiveKit.
  streaming, // The camera track is successfully published.
  reconnecting, // LiveKit is restoring a lost connection.
  stopping, // Camera or session termination is in progress.
  stopped, // Camera publication or the complete session has stopped.
  error, // A session or streaming operation has failed.
} // Ends the lifecycle enum.

class SessionLifecycleViewState {
  // Holds the session information displayed by Flutter.
  final SessionLifecycleStatus status; // Stores the current lifecycle state.
  final String? sessionId; // Stores the backend session UUID.
  final String? roomName; // Stores the authorized LiveKit room.
  final String? backendStatus; // Stores the latest backend status.
  final String? errorMessage; // Stores a safe error message.
  final LocalVideoTrack? videoTrack; // Stores the published camera track.

  const SessionLifecycleViewState({
    // Creates an immutable session state.
    required this.status, // Requires a lifecycle state.
    this.sessionId, // Allows no session ID before creation.
    this.roomName, // Allows no room before creation.
    this.backendStatus, // Allows an unknown backend state.
    this.errorMessage, // Allows no error during normal operation.
    this.videoTrack, // Allows no video when the camera is stopped.
  }); // Ends the constructor.
} // Ends SessionLifecycleViewState.

final sessionLiveKitServiceProvider = Provider<LiveKitStreamingService>((ref) {
  // Makes the LiveKit service replaceable during testing.
  return LiveKitStreamingService(); // Creates the existing publisher.
}); // Ends the provider.

class SessionLifecycleController extends Notifier<SessionLifecycleViewState> {
  // Coordinates the complete mobile session lifecycle.

  late SessionApiService _api; // Holds the FastAPI session service.
  late LiveKitStreamingService _livekit; // Holds the LiveKit publisher.
  late BackendAuthController _auth; // Holds backend authentication.

  StreamingSession? _session; // Keeps the current backend session in memory.
  String? _backendToken; // Keeps the backend Bearer token in memory.

  Future<void>? _startOperation; // Tracks an unfinished Start operation.
  Future<void>?
  _cameraStopOperation; // Tracks an unfinished Stop Camera operation.
  Future<void>?
  _sessionStopOperation; // Tracks an unfinished Stop Session operation.

  Timer? _reconnectTimer; // Limits the LiveKit reconnection waiting period.

  bool _stopRequested =
      false; // Prevents camera startup after an intentional Stop.
  bool _sessionStopRequested = false; // Gives full-session termination priority over camera-only cleanup.
  bool _disposed = false; // Prevents state updates after Riverpod disposal.

  @override // Implements Riverpod's initialization method.
  SessionLifecycleViewState build() {
    // Initializes the session controller.

    _api = ref.read(
      sessionApiServiceProvider,
    ); // Retrieves the FastAPI service.
    _livekit = ref.read(
      sessionLiveKitServiceProvider,
    ); // Retrieves the LiveKit service.
    _auth = ref.read(
      backendAuthControllerProvider.notifier,
    ); // Retrieves authentication.

    _livekit.onStateChanged =
        _handleLiveKitChange; // Subscribes to LiveKit state changes.

    ref.onDispose(() {
      // Registers resource cleanup when Riverpod disposes this controller.
      _disposed = true; // Prevents future state updates.
      _stopRequested = true; // Cancels pending camera startup.
      _sessionStopRequested =
          true; // Prevents camera-only operations during disposal.
      _reconnectTimer?.cancel(); // Cancels the reconnection timeout.
      _livekit.onStateChanged = null; // Removes the LiveKit callback.

      unawaited(_disposeResources()); // Starts final resource cleanup.
    }); // Ends the disposal callback.

    return const SessionLifecycleViewState(
      // Creates the initial application state.
      status: SessionLifecycleStatus.idle, // Starts without an active session.
    ); // Returns the initial state.
  } // Ends build.

  void _emit(SessionLifecycleStatus next, {String? error}) {
    // Publishes a controlled lifecycle state transition.

    if (_disposed) {
      return; // Prevents updates after disposal.
    }

    state = SessionLifecycleViewState(
      // Replaces the previous immutable state.
      status: next, // Stores the new lifecycle state.
      sessionId: _session?.sessionId, // Exposes the current session ID.
      roomName: _session?.roomName, // Exposes the current LiveKit room.
      backendStatus: _session == null ? null : state.backendStatus, // Preserves backend status for the active session.
      errorMessage: error, // Stores the optional error.
      videoTrack: next == SessionLifecycleStatus.streaming
          ? _livekit.cameraTrack
          : null, // Exposes video only when publication is confirmed.
    ); // Completes the state update.

    debugPrint(
      'Streaming lifecycle: ${next.name}',
    ); // Logs only the non-sensitive state name.
  } // Ends _emit.

  String _safeError(Object error) {
    // Converts failures into safe user-facing messages.

    if (error is SessionApiException) {
      return error.message; // Uses sanitized FastAPI error messages.
    }

    if (error is StateError) {
      return error.message.toString(); // Uses locally defined streaming errors.
    }

    return 'The streaming operation failed. Please try again.'; // Hides unexpected internal details.
  } // Ends _safeError.

  void _handleLiveKitChange() {
    // Responds to connection events from LiveKit.

    if (_disposed ||
        _stopRequested ||
        _sessionStopRequested ||
        _sessionStopOperation != null) {
      return; // Ignores events during intentional shutdown.
    }

    switch (_livekit.status) {
      // Examines the current LiveKit connection state.

      case StreamingStatus.connecting:
        // Handles an ongoing connection attempt.
        if (_session != null &&
            state.status == SessionLifecycleStatus.reconnecting) {
          // LiveKit can report Connecting while restoring an existing room.
          // Keep the user-facing state and its bounded recovery deadline.
          _emit(SessionLifecycleStatus.reconnecting);
          _startReconnectDeadline();
          break;
        }
        _emit(SessionLifecycleStatus.connecting); // Displays Connecting.
        break; // Ends this branch.

      case StreamingStatus.connected:
        // Handles a successful LiveKit connection.
        _reconnectTimer?.cancel(); // Cancels the reconnection timeout.

        if (_livekit.cameraTrack != null) {
          // Confirms that a camera track is available.
          _emit(SessionLifecycleStatus.streaming); // Displays Streaming.
        } else {
          // Handles a connected room without a camera track.
          _emit(
            SessionLifecycleStatus.connecting,
          ); // Avoids displaying false Streaming.
        }

        break; // Ends this branch.

      case StreamingStatus.reconnecting:
        // Handles a temporary network interruption.
        _emit(SessionLifecycleStatus.reconnecting); // Displays Reconnecting.
        _startReconnectDeadline(); // Starts the bounded recovery period.
        break; // Ends this branch.

      case StreamingStatus.failed:
        // Handles a failed connection.
        if (_startOperation == null && _session != null) {
          // Checks whether this was an established session.
          unawaited(_handleUnexpectedFailure()); // Starts failure cleanup.
        }
        break; // Ends this branch.

      case StreamingStatus.disconnected:
        // Handles an unexpected disconnection.
        if (state.status == SessionLifecycleStatus.streaming ||
            state.status == SessionLifecycleStatus.reconnecting) {
          // Checks whether an active stream was interrupted.
          unawaited(
            _handleUnexpectedFailure(),
          ); // Cleans up the unexpected termination.
        }
        break; // Ends this branch.
    } // Ends LiveKit status handling.
  } // Ends _handleLiveKitChange.

  void _startReconnectDeadline() {
    // Sets a timeout without creating a competing reconnection loop.

    _reconnectTimer?.cancel(); // Removes an existing timeout.

    _reconnectTimer = Timer(const Duration(seconds: 30), () {
      // Allows LiveKit 30 seconds to recover.

      if (_disposed || _stopRequested || _sessionStopRequested) {
        return; // Ignores timeouts during shutdown.
      }

      if (state.status != SessionLifecycleStatus.reconnecting) {
        return; // Ignores a connection that has already recovered.
      }

      unawaited(
        _handleUnexpectedFailure(),
      ); // Terminates an unrecovered connection.
    }); // Ends the timer.
  } // Ends _startReconnectDeadline.

  Future<void> _handleUnexpectedFailure() async {
    // Cleans up a stream that has unexpectedly failed.

    if (_disposed || _sessionStopOperation != null) {
      return; // Avoids duplicate cleanup.
    }

    await stopSession(); // Releases resources and requests backend termination.

    if (!_disposed && state.status == SessionLifecycleStatus.stopped) {
      // Checks whether termination completed successfully.
      _emit(
        SessionLifecycleStatus.error, // Reports the unexpected interruption.
        error: 'The camera connection was lost. Start a new session to try again.', // Provides a recovery message.
      );
    }
  } // Ends _handleUnexpectedFailure.

  Future<void> startSession({String language = 'en'}) {
    // Begins one new backend-authorized camera session.

    if (_disposed) {
      return Future.value(); // Rejects operations after disposal.
    }

    if (_startOperation != null) {
      return _startOperation!; // Reuses an existing Start operation.
    }

    if (_sessionStopOperation != null || _cameraStopOperation != null) {
      return Future.value(); // Prevents starting during cleanup.
    }

    if (_session != null) {
      return Future.value(); // Prevents duplicate backend sessions.
    }

    _stopRequested = false; // Clears a previous camera Stop request.
    _sessionStopRequested =
        false; // Allows a fresh session after previous termination.

    final operation = _createAndPublish(
      language,
    ); // Starts session creation and camera publishing.
    _startOperation = operation; // Prevents duplicate Start operations.

    unawaited(
      operation.whenComplete(() {
        // Registers completion of the Start operation.
        if (identical(_startOperation, operation)) {
          _startOperation = null; // Clears the operation marker.
        }
      }),
    ); // Keeps the UI responsive.

    return operation; // Returns the shared Start operation.
  } // Ends startSession.

  Future<void> _createAndPublish(String language) async {
    // Coordinates FastAPI session creation and LiveKit publishing.

    try {
      // Handles backend and LiveKit errors.

      final token = _auth.validAccessToken; // Retrieves the authenticated user's backend token.

      if (token == null) {
        // Checks whether the user is authenticated.
        throw const SessionApiException(
          'Please sign in before starting a session.',
        ); // Prevents unauthenticated session creation.
      }

      _backendToken = token; // Retains the token for authenticated status and Stop requests.

      _emit(
        SessionLifecycleStatus.creatingSession,
      ); // Displays Creating Session.

      _session = await _api.createSession(
        // Requests an authorized session from FastAPI.
        accessToken: token, // Sends the backend Bearer token.
        language: language, // Sends the selected language.
      ); // Receives validated LiveKit credentials.

      if (_disposed || _stopRequested) {
        return; // Prevents camera startup after cancellation.
      }

      await _connectCamera(); // Connects and publishes video using backend credentials.
    } catch (error) {
      // Handles session creation or camera startup errors.

      if (_disposed || _stopRequested) {
        return; // Leaves cleanup to the pending Stop operation.
      }

      await _cleanupFailedStart(
        _safeError(error),
      ); // Releases resources and reports failure.
    }
  } // Ends _createAndPublish.

  Future<void> _connectCamera() async {
    // Connects to the room authorized by FastAPI.

    var active = _session; // Reads the current backend-issued credentials.

    if (active == null) {
      // Checks that a session exists.
      throw StateError(
        'No authorized session is available.',
      ); // Prevents unauthorized connection.
    }

    if (!active.tokenExpiresAt.isAfter(
      DateTime.now().toUtc().add(const Duration(seconds: 30)),
    )) {
      final token = _backendToken;
      if (token == null) {
        throw StateError('Sign in again to refresh camera credentials.');
      }
      active = await _api.refreshCameraCredentials(
        sessionId: active.sessionId,
        accessToken: token,
      );
      _session = active;
    }

    _emit(SessionLifecycleStatus.connecting); // Displays Connecting.

    await _livekit.start(
      // Uses the existing rear-camera publishing service.
      serverUrl: active.livekitUrl, // Uses the URL returned by FastAPI.
      token: active.publisherToken, // Uses the temporary publisher token.
    ); // Waits for camera publication or failure.

    if (_disposed || _stopRequested) {
      return; // Ignores late completion after cancellation.
    }

    if (_livekit.status != StreamingStatus.connected ||
        _livekit.cameraTrack == null) {
      // Confirms successful video publication.
      throw StateError(
        _livekit.errorMessage ?? 'The camera could not start streaming.',
      ); // Rejects incomplete publication.
    }

    _emit(
      SessionLifecycleStatus.streaming,
    ); // Displays Streaming after publication is confirmed.

    unawaited(refreshBackendStatus()); // Retrieves the latest backend status.
  } // Ends _connectCamera.

  Future<void> _cleanupFailedStart(String message) async {
    // Cleans up local and backend resources when startup fails.

    var localCleanupFailed = false; // Tracks whether camera cleanup failed.

    try {
      await _livekit.stop(); // Releases partially opened LiveKit resources.
      localCleanupFailed =
          _livekit.status ==
          StreamingStatus.failed; // Checks SDK cleanup status.
    } catch (_) {
      localCleanupFailed = true; // Records the cleanup failure.
    }

    final active = _session; // Retains the session reference for cleanup.
    final token =
        _backendToken; // Retrieves the session's authentication token.

    if (active != null) {
      // Handles a session that FastAPI already created.

      if (token == null) {
        // Checks whether backend cleanup can be authenticated.
        _emit(
          SessionLifecycleStatus.error,
          error: '$message Backend authorization is unavailable for cleanup.',
        );
        return; // Preserves the session ID for a future retry.
      }

      try {
        await _requestBackendStop(
          sessionId: active.sessionId, // Stops the session just created.
          accessToken: token, // Authenticates the request.
        );
      } catch (_) {
        _emit(
          SessionLifecycleStatus.error,
          error:
              '$message Backend termination could not be confirmed. Retry Stop Session.',
        );
        return; // Preserves the session ID and token for retry.
      }
    }

    if (localCleanupFailed) {
      // Checks whether the camera was successfully released.
      _emit(
        SessionLifecycleStatus.error,
        error: '$message Local camera cleanup could not be confirmed.',
      );
      return; // Preserves the session reference for recovery.
    }

    _session = null; // Releases credentials after confirmed cleanup.
    _backendToken = null; // Releases the backend token.

    _emit(
      SessionLifecycleStatus.error,
      error: message,
    ); // Displays the original startup error.
  } // Ends _cleanupFailedStart.

  Future<void> stopCamera() {
    // Stops video publication while preserving the backend session.

    if (_disposed) {
      return Future.value(); // Rejects operations after disposal.
    }

    if (_sessionStopOperation != null) {
      return _sessionStopOperation!; // Gives priority to full-session termination.
    }

    if (_sessionStopRequested) {
      return Future.value(); // Prevents camera-only cleanup after full Stop was requested.
    }

    if (_cameraStopOperation != null) {
      return _cameraStopOperation!; // Prevents duplicate camera Stops.
    }

    _stopRequested = true; // Cancels pending camera startup.
    _reconnectTimer?.cancel(); // Cancels reconnection monitoring.

    _emit(SessionLifecycleStatus.stopping); // Displays Stopping.

    final operation = _pauseCamera(); // Starts camera-only cleanup.
    _cameraStopOperation = operation; // Stores the active operation.

    unawaited(
      operation.whenComplete(() {
        // Registers completion of camera cleanup.
        if (identical(_cameraStopOperation, operation)) {
          _cameraStopOperation = null; // Clears the operation marker.
        }
      }),
    ); // Does not block the caller.

    return operation; // Allows the UI to await camera shutdown.
  } // Ends stopCamera.

  Future<void> _pauseCamera() async {
    // Stops camera publication without terminating the backend session.

    await _startOperation; // Waits for an ongoing Start operation to finish.

    var localCleanupFailed = false; // Tracks camera cleanup failures.

    try {
      await _livekit.stop(); // Stops the camera and disconnects LiveKit.
      localCleanupFailed =
          _livekit.status == StreamingStatus.failed; // Verifies cleanup.
    } catch (_) {
      localCleanupFailed = true; // Records a cleanup exception.
    }

    if (_disposed || _sessionStopRequested || _sessionStopOperation != null) {
      return; // Leaves Stopping under full-session termination control.
    }

    if (localCleanupFailed) {
      // Handles incomplete camera cleanup.
      _emit(
        SessionLifecycleStatus.error,
        error: 'Camera cleanup could not be confirmed. Retry Stop Session.',
      );
      return; // Preserves the backend session for recovery.
    }

    _emit(SessionLifecycleStatus.stopped); // Confirms camera-only shutdown.
  } // Ends _pauseCamera.

  Future<void> resumeCamera() {
    // Restarts camera publication using the existing backend session.

    if (_disposed || _session == null || _sessionStopRequested) {
      return Future.value(); // Requires a valid session that is not being terminated.
    }

    if (_startOperation != null) {
      return _startOperation!; // Reuses an ongoing startup.
    }

    if (_cameraStopOperation != null || _sessionStopOperation != null) {
      return Future.value(); // Prevents resuming during cleanup.
    }

    if (state.status != SessionLifecycleStatus.stopped) {
      return Future.value(); // Allows Resume only after an intentional camera Stop.
    }

    _stopRequested = false; // Clears the previous camera Stop request.

    final operation =
        _resumeExistingSession(); // Restarts the existing authorized session.
    _startOperation = operation; // Prevents duplicate Resume operations.

    unawaited(
      operation.whenComplete(() {
        // Registers completion of Resume.
        if (identical(_startOperation, operation)) {
          _startOperation = null; // Clears the operation marker.
        }
      }),
    ); // Keeps the UI responsive.

    return operation; // Returns the Resume operation.
  } // Ends resumeCamera.

  Future<void> _resumeExistingSession() async {
    // Reuses the current backend session instead of creating another one.

    try {
      await _connectCamera(); // Publishes using the existing credentials.
    } catch (error) {
      if (_disposed || _stopRequested || _sessionStopRequested) {
        return; // Gives intentional Stop operations priority.
      }

      try {
        await _livekit.stop(); // Releases a partially opened camera connection.
      } catch (_) {
        debugPrint(
          'Streaming lifecycle: resume cleanup was incomplete',
        ); // Logs no credentials.
      }

      _emit(
        SessionLifecycleStatus.error,
        error: _safeError(error),
      ); // Displays a safe Resume failure.
    }
  } // Ends _resumeExistingSession.

  Future<void> stopSession() {
    // Terminates the backend session and local camera publication.

    if (_disposed) {
      return Future.value(); // Rejects operations after disposal.
    }

    if (_sessionStopOperation != null) {
      return _sessionStopOperation!; // Prevents duplicate Stop Session requests.
    }

    _stopRequested = true; // Prevents pending camera startup.
    _sessionStopRequested = true; // Gives full-session termination priority.
    _reconnectTimer?.cancel(); // Cancels reconnection monitoring.

    _emit(
      SessionLifecycleStatus.stopping,
    ); // Displays Stopping until termination is confirmed.

    final operation = _terminateSession(); // Starts coordinated cleanup.
    _sessionStopOperation =
        operation; // Records the active termination operation.

    unawaited(
      operation.whenComplete(() {
        // Registers completion of full-session termination.
        if (identical(_sessionStopOperation, operation)) {
          _sessionStopOperation = null; // Clears the operation marker.
        }
      }),
    ); // Keeps the UI responsive.

    return operation; // Allows the caller to await termination.
  } // Ends stopSession.

  Future<void> _waitForBackendTermination({
    required String sessionId, // Identifies the session being stopped.
    required String accessToken, // Authenticates backend status requests.
  }) async {
    // Waits for FastAPI to confirm final termination.

    for (var attempt = 0; attempt < 5; attempt++) {
      // Performs a maximum of five bounded termination checks.

      if (attempt > 0) {
        await Future<void>.delayed(
          const Duration(seconds: 2),
        ); // Waits between status checks.
      }

      final response = await _api.getSessionStatus(
        sessionId: sessionId, // Queries the same session.
        accessToken: accessToken, // Uses the session owner's token.
      );

      final backendStatus =
          response['status']; // Reads the canonical backend status.

      if (backendStatus == 'stopped') {
        return; // Confirms successful termination.
      }

      if (backendStatus == 'failed') {
        throw const SessionApiException(
          'Backend session termination failed.',
        ); // Rejects an unsuccessful termination.
      }

      if (backendStatus != 'stopping') {
        // Rejects a response that is neither terminal nor a valid pending state.
        throw const SessionApiException(
          'Invalid backend session termination status.',
        );
      }

      if (attempt == 4) {
        // Leaves the final pending state available for an explicit later retry.
        continue;
      }

      final retryResult = await _api.stopSession(
        // Retries FastAPI's idempotent cleanup operation.
        sessionId: sessionId, // Uses the same backend session.
        accessToken: accessToken, // Uses the same authorized user token.
      );

      if (retryResult == 'stopped') {
        // Accepts a cleanup operation that completed during the retry request.
        return;
      }

      if (retryResult != 'stopping') {
        // Rejects an unexpected retry response instead of claiming success.
        throw const SessionApiException('Unexpected backend Stop response.');
      }
    }

    throw const SessionApiException(
      'Backend session is still stopping. Please retry Stop Session shortly.',
    ); // Preserves the session for a future retry.
  } // Ends _waitForBackendTermination.

  Future<void> _requestBackendStop({
    required String sessionId, // Identifies the session to terminate.
    required String accessToken, // Authorizes the Stop request.
  }) async {
    // Requests backend termination and verifies its completion.

    final result = await _api.stopSession(
      sessionId: sessionId, // Sends Stop for the correct session.
      accessToken: accessToken, // Sends the backend authentication token.
    );

    if (result == 'stopping') {
      // Handles asynchronous backend termination.
      await _waitForBackendTermination(
        sessionId: sessionId, // Confirms the same session reaches Stopped.
        accessToken: accessToken, // Continues authenticated status checks.
      );
      return; // Returns only after confirmation.
    }

    if (result != 'stopped') {
      // Rejects unexpected backend responses.
      throw const SessionApiException('Unexpected backend Stop response.');
    }
  } // Ends _requestBackendStop.

  Future<void> _terminateSession() async {
    // Coordinates local camera cleanup and backend termination.

    await _startOperation; // Waits for pending session creation or camera startup.
    await _cameraStopOperation; // Waits for an unfinished camera-only Stop.

    var localCleanupFailed = false; // Tracks local cleanup independently.

    if (_livekit.status != StreamingStatus.disconnected) {
      // Avoids stopping an already disconnected camera a second time.

      try {
        await _livekit.stop(); // Disconnects and releases camera resources.
        localCleanupFailed =
            _livekit.status == StreamingStatus.failed; // Checks SDK cleanup.
      } catch (_) {
        localCleanupFailed = true; // Records the local cleanup failure.
      }
    }

    final active = _session; // Retains the session ID during termination.
    final token =
        _backendToken; // Retains credentials until backend Stop is confirmed.

    if (active != null) {
      // Handles an existing backend session.

      if (token == null) {
        // Checks whether backend authorization is available.

        if (!_disposed) {
          _emit(
            SessionLifecycleStatus.error,
            error: 'Backend authorization is unavailable. Sign in again to terminate this session.',
          );
        }

        return; // Preserves the session for a future recovery attempt.
      }

      try {
        await _requestBackendStop(
          sessionId: active.sessionId, // Stops the session created by FastAPI.
          accessToken: token, // Authorizes Stop and status requests.
        );
      } catch (error) {
        // Handles an unsuccessful or unconfirmed backend termination.

        if (!_disposed) {
          _emit(
            SessionLifecycleStatus.error,
            error:
                'Backend termination was not confirmed. ${_safeError(error)}',
          );
        }

        return; // Preserves the session ID and token for retry.
      }
    }

    if (localCleanupFailed) {
      // Handles incomplete local camera cleanup.

      if (!_disposed) {
        _emit(
          SessionLifecycleStatus.error,
          error: 'The backend stopped, but local camera cleanup could not be confirmed. Retry Stop Session.',
        );
      }

      return; // Keeps session information until cleanup is retried.
    }

    _session =
        null; // Releases publisher credentials after confirmed termination.
    _backendToken = null; // Releases the retained backend token.

    if (_disposed) {
      return; // Prevents state updates after Riverpod disposal.
    }

    _emit(
      SessionLifecycleStatus.stopped,
    ); // Confirms complete local and backend shutdown.
  } // Ends _terminateSession.

  Future<void> refreshBackendStatus() async {
    // Retrieves the backend's authoritative session status.

    final active = _session; // Captures the current session.
    final token = _backendToken; // Captures the backend authentication token.

    if (_disposed || active == null || token == null || _sessionStopRequested) {
      return; // Skips requests without an active session or during termination.
    }

    try {
      // Requests the current backend lifecycle state.

      final response = await _api.getSessionStatus(
        sessionId: active.sessionId, // Identifies the current session.
        accessToken: token, // Authorizes the request.
      );

      if (_disposed || _session?.sessionId != active.sessionId) {
        return; // Ignores stale responses from previous sessions.
      }

      final backendStatus =
          response['status'] as String; // Reads the backend status.

      state = SessionLifecycleViewState(
        // Updates backend information without changing local streaming state.
        status: state.status, // Preserves the current local lifecycle state.
        sessionId: active.sessionId, // Preserves the session UUID.
        roomName: active.roomName, // Preserves the LiveKit room.
        backendStatus: backendStatus, // Stores the latest backend status.
        errorMessage: state.errorMessage, // Preserves existing errors.
        videoTrack: state.videoTrack, // Preserves the confirmed camera preview.
      ); // Completes the state update.

      if (backendStatus == 'stopped' || backendStatus == 'failed') {
        // Detects a terminal backend state.
        await stopSession(); // Cleans up local resources and confirms termination.
      }
    } on SessionApiException {
      // Handles temporary backend status errors.
      debugPrint(
        'Streaming lifecycle: backend status unavailable',
      ); // Logs no tokens or private information.
    }
  } // Ends refreshBackendStatus.

  Future<void> _disposeResources() async {
    // Performs best-effort cleanup when Riverpod disposes the controller.

    try {
      await _startOperation; // Waits for an unfinished Start operation.
      await _cameraStopOperation; // Waits for an unfinished camera Stop.
      await _sessionStopOperation; // Waits for an unfinished full-session Stop.
    } catch (_) {
      debugPrint(
        'Streaming lifecycle: pending operation failed during disposal',
      ); // Logs no sensitive information.
    }

    try {
      await _livekit.stop(); // Releases local camera and LiveKit resources.
    } catch (_) {
      debugPrint(
        'Streaming lifecycle: local cleanup failed during disposal',
      ); // Continues to backend cleanup.
    }

    final active = _session; // Reads any remaining backend session.
    final token =
        _backendToken; // Reads the retained backend authorization token.

    if (active != null && token != null) {
      // Attempts to terminate an orphaned backend session.

      try {
        await _requestBackendStop(
          sessionId: active.sessionId, // Stops the remaining backend session.
          accessToken: token, // Authenticates the cleanup request.
        );
      } catch (_) {
        debugPrint(
          'Streaming lifecycle: backend cleanup unconfirmed during disposal',
        ); // Logs no credentials.
      }
    }

    _session = null; // Releases session credentials from memory.
    _backendToken = null; // Releases the backend token from memory.
  } // Ends _disposeResources.
} // Ends SessionLifecycleController.

final sessionLifecycleControllerProvider =
    NotifierProvider<SessionLifecycleController, SessionLifecycleViewState>(
      // Connects the controller to its immutable state.
      SessionLifecycleController.new, // Creates the controller when needed.
    ); // Ends the provider declaration.
