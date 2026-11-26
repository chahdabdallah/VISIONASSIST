import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../services/device/device_channel.dart';
import '../services/streaming/livekit_streaming_service.dart';
import 'session_lifecycle_controller.dart';

/// What the phone shows about the helper voice call.
class HelperCallState {
  const HelperCallState({
    this.microphoneOn = false,
    this.microphoneWillResume = false,
    this.helperMicrophoneOn = false,
    this.pausedForQuestion = false,
    this.helperTalking = false,
    this.busy = false,
    this.errorMessage,
    this.helperMessage,
  });

  /// The user's microphone is sent to the helper.
  final bool microphoneOn;

  /// The microphone is paused for a question and turns back on afterwards.
  final bool microphoneWillResume;

  /// The dashboard helper has an open microphone.
  final bool helperMicrophoneOn;

  /// A voice question is being recorded.
  final bool pausedForQuestion;

  /// The dashboard helper is holding "Talk" right now.
  final bool helperTalking;

  /// The microphone is being switched.
  final bool busy;

  /// Why the microphone could not be switched, if it failed.
  final String? errorMessage;

  /// The last message typed by the helper, shown for a few seconds.
  final String? helperMessage;
}

/// Helper voice call on the phone. It shares the camera session's LiveKit
/// room but has its own state, so the call never affects the camera session.
class HelperCallController extends Notifier<HelperCallState> {
  late LiveKitStreamingService _livekit;
  bool _busy = false;
  String? _error;
  String? _message;
  Timer? _messageTimer;
  bool _helperWasTalking = false;

  static const _messageShownFor = Duration(seconds: 10);

  @override
  HelperCallState build() {
    _livekit = ref.read(sessionLiveKitServiceProvider);
    _livekit.onCallChanged = _refresh;
    _livekit.onHelperMessage = _showHelperMessage;
    ref.onDispose(() {
      _messageTimer?.cancel();
      if (_livekit.onCallChanged == _refresh) _livekit.onCallChanged = null;
      if (_livekit.onHelperMessage == _showHelperMessage) {
        _livekit.onHelperMessage = null;
      }
    });
    return _read();
  }

  DeviceChannel get _device => ref.read(deviceChannelProvider);

  void _showHelperMessage(String text, String language) {
    _message = text;
    _messageTimer?.cancel();
    _messageTimer = Timer(_messageShownFor, () {
      _message = null;
      _refresh();
    });
    unawaited(_device.vibrate(Haptics.helper));
    unawaited(_device.speak(text, language));
    _refresh();
  }

  HelperCallState _read() => HelperCallState(
    microphoneOn: _livekit.microphoneEnabled,
    microphoneWillResume: _livekit.microphoneWillResume,
    helperMicrophoneOn: _livekit.helperMicrophoneOn,
    pausedForQuestion: _livekit.pausedForQuestion,
    helperTalking: _livekit.helperTalking,
    busy: _busy,
    errorMessage: _error,
    helperMessage: _message,
  );

  void _refresh() {
    try {
      final next = _read();
      final talking = next.helperTalking || next.helperMicrophoneOn;
      if (talking && !_helperWasTalking) {
        // A short buzz so the user knows the voice is the helper's.
        unawaited(_device.vibrate(Haptics.helper));
      }
      _helperWasTalking = talking;
      state = next;
    } catch (_) {
      // Ignored after the provider is disposed.
    }
  }

  /// Turns the user's microphone on or off.
  Future<void> toggleMicrophone() async {
    if (_busy) return;
    _busy = true;
    _error = null;
    _refresh();
    final turnOn = _livekit.pausedForQuestion || _livekit.helperTalking
        ? !_livekit.microphoneWillResume
        : !_livekit.microphoneEnabled;
    try {
      await _livekit.setMicrophoneEnabled(turnOn);
    } on StateError catch (error) {
      _error = error.message.toString();
    } catch (_) {
      _error = 'The microphone could not be switched.';
    } finally {
      _busy = false;
      _refresh();
    }
  }

  /// Silences the call while a voice question is recorded. Never throws.
  Future<void> pauseForQuestion() async {
    try {
      await _livekit.pauseCallForQuestion().timeout(const Duration(seconds: 3));
    } catch (_) {
      // The question recording must never be blocked by the call.
    }
    _refresh();
  }

  /// Restores the call after the voice question recording. Never throws.
  Future<void> resumeAfterQuestion() async {
    try {
      await _livekit.resumeCallAfterQuestion().timeout(
        const Duration(seconds: 3),
      );
    } catch (_) {
      // The question flow continues even if the call cannot be restored.
    }
    _refresh();
  }
}

final helperCallControllerProvider =
    NotifierProvider<HelperCallController, HelperCallState>(
      HelperCallController.new,
    );
