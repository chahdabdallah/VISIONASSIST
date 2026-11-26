import 'package:flutter_riverpod/flutter_riverpod.dart';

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
}

/// Helper voice call on the phone. It shares the camera session's LiveKit
/// room but has its own state, so the call never affects the camera session.
class HelperCallController extends Notifier<HelperCallState> {
  late LiveKitStreamingService _livekit;
  bool _busy = false;
  String? _error;

  @override
  HelperCallState build() {
    _livekit = ref.read(sessionLiveKitServiceProvider);
    _livekit.onCallChanged = _refresh;
    ref.onDispose(() {
      if (_livekit.onCallChanged == _refresh) _livekit.onCallChanged = null;
    });
    return _read();
  }

  HelperCallState _read() => HelperCallState(
    microphoneOn: _livekit.microphoneEnabled,
    microphoneWillResume: _livekit.microphoneWillResume,
    helperMicrophoneOn: _livekit.helperMicrophoneOn,
    pausedForQuestion: _livekit.pausedForQuestion,
    helperTalking: _livekit.helperTalking,
    busy: _busy,
    errorMessage: _error,
  );

  void _refresh() {
    try {
      state = _read();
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
