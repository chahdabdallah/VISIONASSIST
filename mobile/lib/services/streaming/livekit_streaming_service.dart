import 'dart:async'; // Provides unawaited for asynchronous event cleanup.

import 'package:connectivity_plus/connectivity_plus.dart'; // Reports device network availability.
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
  StreamSubscription<List<ConnectivityResult>>?
  _connectivityListener; // Observes definite Android network loss.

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

  void _handleReconnected(Room room) {
    // Handles successful LiveKit reconnection.
    if (!identical(_room, room)) {
      return; // Ignores events from an old session.
    }

    status = StreamingStatus.connected; // Restores Connected.
    errorMessage = null; // Clears any previous error.
    _notifyStateChanged(); // Refreshes the screen and camera track.
  }

  void _handleConnectivityChange(List<ConnectivityResult> results) {
    // Avoids showing Live while Android reports that no network is available.
    if (_room == null ||
        _stopRequested ||
        !results.contains(ConnectivityResult.none)) {
      return; // Lets LiveKit confirm recovery after connectivity returns.
    }

    if (status == StreamingStatus.failed ||
        status == StreamingStatus.disconnected ||
        status == StreamingStatus.reconnecting) {
      return; // Avoids duplicate state notifications.
    }

    status = StreamingStatus.reconnecting; // Reports the loss immediately.
    errorMessage = null; // Keeps the state distinct from a terminal failure.
    _notifyStateChanged(); // Lets Riverpod begin its bounded recovery window.
  }

  Future<void> _startConnectivityMonitoring() async {
    // Observes device-level network loss in addition to LiveKit room events.
    await _connectivityListener?.cancel(); // Replaces any stale subscription.
    _connectivityListener = Connectivity().onConnectivityChanged.listen(
      _handleConnectivityChange,
    ); // Reports a definite offline state without requesting a new connection.

    final current = await Connectivity().checkConnectivity();
    _handleConnectivityChange(current); // Handles a device already offline.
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

      // One 720p layer, no simulcast. With simulcast the SFU often forwarded
      // only the 320x180 layer to the vision worker, where OCR and object
      // detection find nothing. Keep resolution and degrade frame rate on a
      // weak network instead.
      final room = Room(
        roomOptions: const RoomOptions(
          defaultCameraCaptureOptions: CameraCaptureOptions(
            cameraPosition: CameraPosition.back,
            params: VideoParametersPresets.h720_169,
          ),
          defaultVideoPublishOptions: VideoPublishOptions(
            simulcast: false,
            videoEncoding: VideoEncoding(
              // The vision worker samples ~6 fps; 12 fps leaves the whole
              // 2.5 Mbps budget for sharp 720p frames, so the encoder no
              // longer drops to 360p/180p when Wi-Fi or the laptop is busy.
              maxFramerate: 12,
              maxBitrate: 2500 * 1000,
            ),
            degradationPreference: DegradationPreference.maintainResolution,
          ),
        ),
      ); // Creates a new LiveKit room.
      _room = room; // Stores the room for later cleanup.

      await _startConnectivityMonitoring(); // Prevents a false Live state offline.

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
          _handleReconnected(room); // Handles restored connectivity.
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
          params: VideoParametersPresets.h720_169, // 1280x720 capture.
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
    } catch (error) {
      // Handles connection, permission, and publication failures.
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
    final connectivityListener =
        _connectivityListener; // Keeps the network subscription for cleanup.

    _room = null; // Prevents old room events from affecting a new session.
    _roomListener = null; // Removes the saved listener reference.
    _connectivityListener = null; // Prevents stale network events after Stop.

    try {
      if (connectivityListener != null) {
        await connectivityListener
            .cancel(); // Stops Android network monitoring.
      }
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
