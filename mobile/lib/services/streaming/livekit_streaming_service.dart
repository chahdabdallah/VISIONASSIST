import 'dart:async'; // Provides unawaited for asynchronous event cleanup.

import 'package:flutter/foundation.dart' show debugPrint, kDebugMode;

import 'package:livekit_client/livekit_client.dart'; // Provides LiveKit rooms, tracks, and events.
import 'package:permission_handler/permission_handler.dart'; // Handles camera permissions.

enum StreamingStatus {
  disconnected, // No active streaming session.
  connecting, // Attempting to connect to LiveKit.
  connected, // Camera is being published.
  reconnecting, // LiveKit is recovering its connection.
  failed, // Streaming failed.
}

class LiveKitStreamingService {
  Room? _room; // Stores the active LiveKit room.
  EventsListener<RoomEvent>? _roomListener; // Listens for LiveKit events.

  bool _busy = false; // Prevents overlapping Start and Stop operations.
  bool _stopRequested = false; // Remembers a Stop request made during startup.

  StreamingStatus status =
      StreamingStatus.disconnected; // Stores the current status.

  String? errorMessage; // Stores an error message when needed.

  void Function()? onStateChanged; // Notifies Riverpod when streaming changes.

  void _notifyStateChanged() {
    onStateChanged?.call(); // Sends the latest status to the controller.
  }

  LocalVideoTrack? get cameraTrack {
    // Finds the camera track belonging to the phone.
    final participant = _room?.localParticipant;

    if (participant == null) {
      return null; // No participant means no published camera.
    }

    for (final publication in participant.videoTrackPublications) {
      // Examines each video publication.
      if (publication.source == TrackSource.camera) {
        return publication.track; // Returns the camera track.
      }
    }

    return null; // No camera track was found.
  }

  void _handleReconnecting(Room room) {
    // Handles temporary network interruptions.
    if (!identical(_room, room)) {
      return; // Ignores events from an old room.
    }

    status = StreamingStatus.reconnecting; // Shows Reconnecting.
    errorMessage = null; // Clears any previous error.
    _notifyStateChanged(); // Updates the Flutter screen.
  }

  Future<void> _handleReconnected(Room room) async {
    if (!identical(_room, room) || _stopRequested) {
      return;
    }

    // The room has reconnected, but the camera may still be missing.
    status = StreamingStatus.reconnecting;
    errorMessage = null;
    _notifyStateChanged();

    try {
      final participant = room.localParticipant;

      if (participant == null) {
        throw StateError('Camera participant is unavailable.');
      }

      // LiveKit normally restores tracks automatically.
      // Only recover the camera if its publication is missing.
      if (participant.getTrackPublicationBySource(TrackSource.camera) == null) {
        await participant.setCameraEnabled(
          true,
          cameraCaptureOptions: const CameraCaptureOptions(
            cameraPosition: CameraPosition.back,
          ),
        );
      }

      if (!identical(_room, room) || _stopRequested) {
        return;
      }

      if (cameraTrack == null) {
        throw StateError('Camera track was not restored after reconnection.');
      }

      status = StreamingStatus.connected;
      errorMessage = null;
      _notifyStateChanged();
    } catch (error) {
      if (!identical(_room, room) || _stopRequested) {
        return;
      }

      // Release a session that cannot restore its camera.
      try {
        await _cleanup();
      } catch (_) {
        // Preserve the camera restoration error.
      }

      status = StreamingStatus.failed;
      errorMessage = 'Camera recovery failed. Please start the camera again.';
      _notifyStateChanged();
    }
  }

  Future<void> _handleUnexpectedDisconnect(Room room) async {
    // Handles unexpected server or network disconnections.
    if (!identical(_room, room)) {
      return; // Ignores disconnections from old sessions.
    }

    final cleanupFuture = _cleanup(); // Begins releasing room resources.

    status = StreamingStatus.failed; // Reports that streaming has stopped.
    errorMessage =
        'LiveKit disconnected unexpectedly. Please start the camera again.';

    _notifyStateChanged(); // Removes the preview and shows the error.

    try {
      await cleanupFuture; // Completes cleanup.
    } catch (_) {
      // Avoids replacing the disconnect error with a cleanup error.
    }
  }

  Future<void> start({
    required String serverUrl, // Address of the LiveKit server.
    required String token, // Temporary publisher token.
  }) async {
    if (_busy || _room != null) {
      return; // Prevents duplicate sessions.
    }

    _busy = true; // Marks startup as active.
    _stopRequested = false; // Clears an old Stop request.

    status = StreamingStatus.connecting; // Displays Connecting.
    errorMessage = null; // Clears old errors.
    _notifyStateChanged(); // Updates the screen.

    try {
      if (serverUrl.isEmpty || token.isEmpty) {
        // Validates connection settings.
        throw StateError('Streaming configuration is missing.');
      }

      final permission = await Permission.camera
          .request(); // Requests camera access.

      if (!permission.isGranted) {
        // Prevents streaming without camera permission.
        throw StateError('Camera permission is required to start streaming.');
      }

      if (_stopRequested) {
        return; // Cancels startup if Stop was requested.
      }

      final room = Room(); // Creates a new LiveKit room.
      _room = room; // Stores the room for later cleanup.

      final listener = room.createListener(); // Creates the event listener.
      _roomListener = listener; // Stores it for cleanup.

      listener
        ..on<RoomReconnectingEvent>((_) {
          _handleReconnecting(room); // Handles a full reconnection.
        })
        ..on<RoomResumingEvent>((_) {
          _handleReconnecting(room); // Handles signaling reconnection.
        })
        ..on<RoomReconnectedEvent>((_) {
          unawaited(_handleReconnected(room)); // Handles restored connectivity.
        })
        ..on<LocalTrackPublishedEvent>((_) {
          if (identical(_room, room)) {
            _notifyStateChanged(); // Refreshes newly published tracks.
          }
        })
        ..on<RoomDisconnectedEvent>((_) {
          // Handles an unexpected end of the LiveKit session.
          if (identical(_room, room)) {
            unawaited(_handleUnexpectedDisconnect(room));
          }
        });

      await room.connect(
        serverUrl, // Connects to our LiveKit server.
        token, // Authenticates the publisher.
      );

      if (_stopRequested || !identical(_room, room)) {
        return; // Stops if the session was cancelled or disconnected.
      }

      final participant =
          room.localParticipant; // Gets the phone's participant.

      if (participant == null) {
        // Checks whether LiveKit joined successfully.
        throw StateError('Could not join the streaming room.');
      }

      await participant.setCameraEnabled(
        true, // Enables and publishes the camera.
        cameraCaptureOptions: const CameraCaptureOptions(
          cameraPosition: CameraPosition.back, // Uses the rear camera.
        ),
      );

      if (_stopRequested || !identical(_room, room)) {
        return; // Avoids reporting a cancelled session as connected.
      }

      if (cameraTrack == null) {
        // Makes sure the camera track was published.
        throw StateError('The camera video track could not be published.');
      }

      status = StreamingStatus.connected; // Reports successful streaming.
      errorMessage = null; // Clears errors.
      _notifyStateChanged(); // Displays the camera preview.
    } catch (error, stackTrace) {
      // Record the actual startup failure for local debugging.
      final safeError = error.toString().replaceAll(
        RegExp(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+'),
        '[REDACTED_TOKEN]',
      );

      if (kDebugMode) {
        debugPrint('VISIONASSIST_STREAM_ERROR: ${error.runtimeType}: $safeError');
        debugPrint('VISIONASSIST_STREAM_STACK: $stackTrace');
      }
      try {
        await _cleanup(); // Releases any partially opened room.
      } catch (_) {
        // Preserves the original error when cleanup also fails.
      }

      if (!_stopRequested) {
        status = StreamingStatus.failed; // Displays Failed.

        errorMessage = error is StateError
            ? error.message
                  .toString() // Shows our specific error.
            : 'Could not start the camera stream. Check the server and connection.';

        _notifyStateChanged(); // Displays the failure.
      }
    } finally {
      if (_stopRequested) {
        // Finishes a Stop request made during startup.
        try {
          await _cleanup(); // Makes sure the camera is released.
          status = StreamingStatus.disconnected; // Reports Disconnected.
          errorMessage = null; // Clears errors.
        } catch (_) {
          status = StreamingStatus.failed; // Reports cleanup failure.
          errorMessage = 'Could not stop the camera cleanly.';
        }

        _stopRequested = false; // Clears the cancellation request.
        _notifyStateChanged(); // Updates the screen.
      }

      _busy = false; // Allows the next operation.
    }
  }

  Future<void> stop() async {
    // Stops the camera session.
    if (_busy) {
      _stopRequested = true; // Requests cancellation if startup is active.
      return; // Startup will perform cleanup when it finishes.
    }

    _busy = true; // Prevents overlapping operations.

    try {
      await _cleanup(); // Stops the camera and closes the room.
      status = StreamingStatus.disconnected; // Displays Disconnected.
      errorMessage = null; // Clears errors.
    } catch (_) {
      status = StreamingStatus.failed; // Reports cleanup failure.
      errorMessage = 'Could not stop the camera cleanly.';
    } finally {
      _busy = false; // Unlocks future operations.
      _notifyStateChanged(); // Refreshes the Flutter screen.
    }
  }

  Future<void> _cleanup() async {
    // Releases all resources used by the current session.
    final room = _room; // Keeps a local reference to the room.
    final listener = _roomListener; // Keeps a local listener reference.

    _room = null; // Prevents old room events from affecting a new session.
    _roomListener = null; // Removes the saved listener reference.

    try {
      if (listener != null) {
        await listener.dispose(); // Stops receiving LiveKit events.
      }
    } finally {
      if (room != null) {
        try {
          await room.localParticipant?.setCameraEnabled(
            false, // Stops publishing camera video.
          );
        } finally {
          try {
            await room.disconnect(); // Disconnects from the LiveKit room.
          } finally {
            await room.dispose(); // Releases remaining room resources.
          }
        }
      }
    }
  }
}
