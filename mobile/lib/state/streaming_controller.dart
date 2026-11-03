import 'dart:async'; // Provides unawaited for cleanup.

import 'package:flutter_riverpod/flutter_riverpod.dart'; // Provides Riverpod.
import 'package:livekit_client/livekit_client.dart'; // Provides LocalVideoTrack.

import '../services/streaming/livekit_streaming_service.dart'; // Imports the LiveKit service.

class StreamingViewState {
  // Stores the data displayed by Camera Session.
  final StreamingStatus status; // Current streaming status.
  final String? errorMessage; // Error to display, if any.
  final LocalVideoTrack? videoTrack; // Track used for the camera preview.

  const StreamingViewState({
    required this.status, // Requires a streaming status.
    this.errorMessage, // Allows an optional error.
    this.videoTrack, // Allows an optional camera track.
  });
}

class StreamingController extends Notifier<StreamingViewState> {
  // Connects our streaming service to the Flutter interface.
  final LiveKitStreamingService _service =
      LiveKitStreamingService(); // Creates the service.

  bool _isDisposed = false; // Tracks whether Riverpod has disposed this state.

  @override
  StreamingViewState build() {
    // Initializes the controller.
    _isDisposed = false; // Marks the controller as active.

    _service.onStateChanged =
        _refreshFromService; // Receives LiveKit status updates.

    ref.onDispose(() {
      // Runs when Riverpod disposes this provider.
      _isDisposed = true; // Prevents later state updates.
      _service.onStateChanged = null; // Disconnects the callback.
      unawaited(_service.stop()); // Releases streaming resources.
    });

    return const StreamingViewState(
      status: StreamingStatus.disconnected, // Starts disconnected.
    );
  }

  void _refreshFromService() {
    // Copies the latest LiveKit information into Riverpod.
    if (_isDisposed) {
      return; // Avoids updating disposed state.
    }

    state = StreamingViewState(
      status: _service.status, // Reads the service connection status.
      errorMessage: _service.errorMessage, // Reads the latest error.
      videoTrack: _service.cameraTrack, // Reads the published camera track.
    );
  }

  Future<void> start({
    required String serverUrl, // LiveKit server address.
    required String token, // Temporary publisher token.
  }) async {
    // Prevents starting if a session is already active.
    if (state.status == StreamingStatus.connecting ||
        state.status == StreamingStatus.connected ||
        state.status == StreamingStatus.reconnecting) {
      return; // Ignores repeated Start requests.
    }

    state = const StreamingViewState(
      status: StreamingStatus.connecting, // Displays Connecting immediately.
    );

    await _service.start(
      serverUrl: serverUrl, // Passes the server address.
      token: token, // Passes the publisher token.
    );

    _refreshFromService(); // Displays the final startup result.
  }

  Future<void> stop() async {
    // Stops the current streaming session.
    await _service.stop(); // Releases the camera and LiveKit connection.

    _refreshFromService(); // Displays the stopped state.
  }
}

final streamingControllerProvider =
    NotifierProvider<StreamingController, StreamingViewState>(
      StreamingController.new, // Creates the Riverpod controller.
    );
