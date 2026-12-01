import 'dart:async'; // Provides unawaited for asynchronous event cleanup.
import 'dart:convert'; // Encodes the small helper-call messages.

import 'package:connectivity_plus/connectivity_plus.dart'; // Reports device network availability.
// flutter_webrtc comes with livekit_client; only its volume helper is used.
// ignore: depend_on_referenced_packages
import 'package:flutter_webrtc/flutter_webrtc.dart' as rtc; // Amplifies the helper's voice.
import 'package:livekit_client/livekit_client.dart'; // Provides LiveKit rooms, tracks, and events.
import 'package:permission_handler/permission_handler.dart'; // Handles camera permissions.

import '../device/device_channel.dart'; // Reads the battery level for the dashboard.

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

  /// Notifies the helper-call screen state. Kept apart from [onStateChanged]
  /// so audio events never affect the camera session logic.
  void Function()? onCallChanged;

  /// Receives a typed message from the dashboard helper (text, language).
  void Function(String text, String language)? onHelperMessage;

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
              maxFramerate: 24,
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
        })
        // Helper voice call: the dashboard helper's microphone.
        ..on<TrackSubscribedEvent>((event) {
          if (identical(_room, room) && event.track is RemoteAudioTrack) {
            unawaited(_preferSpeaker());
            unawaited(_makeHelperLoud(event.track));
            if (_pausedForQuestion) unawaited(event.track.disable());
            _notifyCallChanged();
          }
        })
        ..on<TrackUnsubscribedEvent>((_) {
          if (identical(_room, room)) _notifyCallChanged();
        })
        ..on<TrackMutedEvent>((_) {
          if (identical(_room, room)) _notifyCallChanged();
        })
        ..on<TrackUnmutedEvent>((_) {
          if (identical(_room, room)) _notifyCallChanged();
        })
        ..on<ParticipantDisconnectedEvent>((_) {
          if (identical(_room, room)) _notifyCallChanged();
        })
        ..on<DataReceivedEvent>((event) {
          if (identical(_room, room) && event.topic == callTopic) {
            unawaited(_handleCallMessage(room, event.data));
          }
        })
        ..on<ParticipantConnectedEvent>((event) {
          // A dashboard just joined: tell it the phone's battery/network now.
          if (identical(_room, room) &&
              event.participant.identity.startsWith('dashboard_')) {
            unawaited(_sendPhoneStatus(room));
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
      _startStatusUpdates(room); // Battery and network for the dashboard.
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
    // A new camera start always begins with the microphone muted.
    _pausedForQuestion = false;
    _restoreMicAfterQuestion = false;
    _helperTalking = false;
    _restoreMicAfterHelper = false;
    _speakerPreferred = false;
    _pendingHelperMessages.clear();
    _statusTimer?.cancel();
    _statusTimer = null;
    _notifyCallChanged();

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

  // ---- Helper voice call (dashboard <-> phone) ----------------------------
  // The phone microphone starts muted. The dashboard helper's voice plays on
  // the phone speaker. While a voice question is recorded, the helper is
  // silenced on the phone and the phone microphone is released, so only the
  // user's question is recorded; both come back afterwards.

  static const callTopic = 'visionassist.call';

  /// No automatic gain: it would boost the other device's sound in the same
  /// room into a loud feedback squeal. Echo cancellation stays on.
  static const _microphoneOptions = AudioCaptureOptions(
    autoGainControl: false,
  );

  bool _pausedForQuestion = false;
  bool _restoreMicAfterQuestion = false;
  bool _helperTalking = false;
  bool _restoreMicAfterHelper = false;
  bool _speakerPreferred = false;
  final List<(String, String)> _pendingHelperMessages = [];
  Timer? _statusTimer;
  static const _statusInterval = Duration(seconds: 30);

  // ---- Phone status for the dashboard (battery and network) ---------------

  void _startStatusUpdates(Room room) {
    _statusTimer?.cancel();
    unawaited(_sendPhoneStatus(room));
    _statusTimer = Timer.periodic(_statusInterval, (_) {
      if (identical(_room, room)) unawaited(_sendPhoneStatus(room));
    });
  }

  Future<void> _sendPhoneStatus(Room room) async {
    try {
      final battery = await const DeviceChannel().battery();
      final links = await Connectivity().checkConnectivity();
      final network = links.contains(ConnectivityResult.wifi)
          ? 'wifi'
          : links.contains(ConnectivityResult.mobile)
          ? 'mobile'
          : links.contains(ConnectivityResult.ethernet)
          ? 'ethernet'
          : links.contains(ConnectivityResult.none)
          ? 'none'
          : 'other';
      if (!identical(_room, room)) return;
      await room.localParticipant?.publishData(
        utf8.encode(
          jsonEncode({
            'type': 'phoneStatus',
            'battery': battery?.level,
            'charging': battery?.charging ?? false,
            'network': network,
          }),
        ),
        reliable: true,
        topic: callTopic,
      );
    } catch (_) {
      // The dashboard simply shows the last known status.
    }
  }

  void _deliverHelperMessage(String text, String language) {
    try {
      onHelperMessage?.call(text, language);
    } catch (_) {
      // A display problem never breaks the camera session.
    }
  }

  void _notifyCallChanged() {
    onCallChanged?.call();
  }

  /// Whether the phone microphone is currently sent to the helper.
  bool get microphoneEnabled =>
      _room?.localParticipant?.isMicrophoneEnabled() ?? false;

  /// Whether a voice question is being recorded right now.
  bool get pausedForQuestion => _pausedForQuestion;

  /// Whether the microphone is off only for a moment (question or helper
  /// talking) and turns back on by itself afterwards.
  bool get microphoneWillResume =>
      _restoreMicAfterQuestion || _restoreMicAfterHelper;

  /// Whether the dashboard helper is holding "Talk" right now.
  bool get helperTalking => _helperTalking;

  /// Whether a dashboard helper has an open (unmuted) microphone.
  bool get helperMicrophoneOn {
    final room = _room;
    if (room == null) return false;
    for (final participant in room.remoteParticipants.values) {
      if (!participant.identity.startsWith('dashboard_')) continue;
      for (final publication in participant.audioTrackPublications) {
        if (publication.subscribed && !publication.muted) return true;
      }
    }
    return false;
  }

  /// The helper's voice was hard to hear: amplify it in WebRTC (gain 0-10)
  /// and make sure Android's call volume is not low.
  static const _helperVoiceGain = 2.5;

  Future<void> _makeHelperLoud(Track track) async {
    try {
      await rtc.Helper.setVolume(_helperVoiceGain, track.mediaStreamTrack);
    } catch (_) {
      // Normal volume still works.
    }
    await const DeviceChannel().raiseCallVolume();
  }

  Future<void> _preferSpeaker() async {
    if (_speakerPreferred) return;
    _speakerPreferred = true;
    try {
      await AudioManager.instance.setSpeakerOutputPreferred(true);
    } catch (_) {
      // The default audio output still works.
    }
  }

  void _setHelperAudioEnabled(Room room, bool enabled) {
    for (final participant in room.remoteParticipants.values) {
      for (final publication in participant.audioTrackPublications) {
        final track = publication.track;
        if (track == null) continue;
        unawaited(enabled ? track.enable() : track.disable());
      }
    }
  }

  Future<void> _sendCallState(Room room, {required bool asking}) async {
    try {
      await room.localParticipant?.publishData(
        utf8.encode(jsonEncode({'type': 'asking', 'active': asking})),
        reliable: true,
        topic: callTopic,
      );
    } catch (_) {
      // The dashboard banner is a convenience; recording still works.
    }
  }

  /// Turns the phone microphone on or off for the helper call.
  Future<void> setMicrophoneEnabled(bool enabled) async {
    final room = _room;
    final participant = room?.localParticipant;
    if (room == null ||
        participant == null ||
        status != StreamingStatus.connected) {
      throw StateError('Start the camera before using the microphone.');
    }
    if (_pausedForQuestion) {
      // Applied when the question recording ends.
      _restoreMicAfterQuestion = enabled;
      _notifyCallChanged();
      return;
    }
    if (_helperTalking) {
      // Applied when the helper releases "Talk".
      _restoreMicAfterHelper = enabled;
      _notifyCallChanged();
      return;
    }
    if (enabled) {
      final permission = await Permission.microphone.request();
      if (!permission.isGranted) {
        throw StateError(
          'Microphone permission is required to talk to your helper.',
        );
      }
      await _preferSpeaker();
    }
    await participant.setMicrophoneEnabled(
      enabled,
      audioCaptureOptions: _microphoneOptions,
    );
    _notifyCallChanged();
  }

  /// Walkie-talkie: while the helper talks, the phone microphone is off so
  /// the two devices cannot feed each other's sound back in a loop.
  Future<void> _handleCallMessage(Room room, List<int> data) async {
    try {
      final message = jsonDecode(utf8.decode(data));
      if (message is! Map) return;
      if (message['type'] == 'helperMessage') {
        final raw = message['text'];
        if (raw is! String) return;
        var text = raw.trim();
        if (text.isEmpty) return;
        if (text.length > 300) text = text.substring(0, 300);
        final language = message['language'] == 'fr' ? 'fr' : 'en';
        if (_pausedForQuestion) {
          // Reading it now would record it into the question: wait.
          _pendingHelperMessages.add((text, language));
        } else {
          _deliverHelperMessage(text, language);
        }
        return;
      }
      if (message['type'] != 'helperTalking') return;
      final active = message['active'] == true;
      if (active == _helperTalking) return;
      _helperTalking = active;
      final participant = room.localParticipant;
      if (active) {
        if (!_pausedForQuestion && microphoneEnabled) {
          _restoreMicAfterHelper = true;
          await participant?.setMicrophoneEnabled(
            false,
            audioCaptureOptions: _microphoneOptions,
          );
        }
      } else if (_restoreMicAfterHelper) {
        _restoreMicAfterHelper = false;
        if (!_pausedForQuestion) {
          await participant?.setMicrophoneEnabled(
            true,
            audioCaptureOptions: _microphoneOptions,
          );
        } else {
          _restoreMicAfterQuestion = true;
        }
      }
    } catch (_) {
      // A malformed or late message never breaks the camera session.
    }
    _notifyCallChanged();
  }

  /// Called just before a voice question starts recording.
  Future<void> pauseCallForQuestion() async {
    final room = _room;
    if (room == null || _pausedForQuestion) return;
    _pausedForQuestion = true;
    await _sendCallState(room, asking: true);
    _setHelperAudioEnabled(room, false);
    final micOn = microphoneEnabled;
    _restoreMicAfterQuestion = micOn || _restoreMicAfterHelper;
    _restoreMicAfterHelper = false;
    if (micOn) {
      // Muting stops the capture, which frees the microphone for recording.
      await room.localParticipant?.setMicrophoneEnabled(
        false,
        audioCaptureOptions: _microphoneOptions,
      );
    }
    _notifyCallChanged();
  }

  /// Called when the voice question recording has ended.
  Future<void> resumeCallAfterQuestion() async {
    final room = _room;
    if (!_pausedForQuestion) return;
    _pausedForQuestion = false;
    final restoreMic = _restoreMicAfterQuestion;
    _restoreMicAfterQuestion = false;
    if (room == null) {
      _notifyCallChanged();
      return;
    }
    _setHelperAudioEnabled(room, true);
    if (restoreMic && _helperTalking) {
      _restoreMicAfterHelper = true;
    } else if (restoreMic) {
      await room.localParticipant?.setMicrophoneEnabled(
        true,
        audioCaptureOptions: _microphoneOptions,
      );
    }
    final waiting = List.of(_pendingHelperMessages);
    _pendingHelperMessages.clear();
    for (final (text, language) in waiting) {
      _deliverHelperMessage(text, language);
    }
    await _sendCallState(room, asking: false);
    _notifyCallChanged();
  }
}
