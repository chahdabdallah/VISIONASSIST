import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Vibration patterns (milliseconds: wait, vibrate, wait, vibrate...).
/// Each event has its own rhythm so a blind user can tell them apart.
class Haptics {
  Haptics._();

  // Each vibration is at least 80 ms: shorter pulses are hard to feel on
  // many phones.

  /// Recording a question started: one firm tap.
  static const recordingStarted = <int>[0, 120];

  /// Recording stopped: two clear taps.
  static const recordingStopped = <int>[0, 90, 110, 90];

  /// The spoken answer is ready: three quick taps.
  static const answerReady = <int>[0, 80, 90, 80, 90, 80];

  /// The helper started talking or sent a message: one long buzz.
  static const helper = <int>[0, 300];

  /// The camera is live: one medium buzz.
  static const live = <int>[0, 180];

  /// The camera was paused or the session ended: two long buzzes.
  static const cameraStopped = <int>[0, 250, 150, 250];

  /// The connection was lost: three strong buzzes.
  static const connectionLost = <int>[0, 150, 110, 150, 110, 150];
}

/// The app's small native Android helper (see MainActivity.kt). Every call
/// is best-effort: if the phone cannot do it, nothing breaks.
class DeviceChannel {
  const DeviceChannel();

  static const _channel = MethodChannel('visionassist/device');
  static const _shakeChannel = EventChannel('visionassist/shake');

  Future<void> vibrate(List<int> pattern) async {
    try {
      await _channel.invokeMethod<void>('vibrate', pattern);
    } catch (_) {
      // No vibrator or not available here.
    }
  }

  /// Raises Android's call volume (used by the helper call) if it is low.
  Future<void> raiseCallVolume() async {
    try {
      await _channel.invokeMethod<void>('raiseCallVolume');
    } catch (_) {
      // The user can still use the volume buttons.
    }
  }

  /// Battery level (0-100) and charging state, or null if unknown.
  Future<({int level, bool charging})?> battery() async {
    try {
      final result = await _channel.invokeMapMethod<String, Object?>(
        'battery',
      );
      final level = result?['level'];
      if (level is! int || level < 0 || level > 100) return null;
      return (level: level, charging: result?['charging'] == true);
    } catch (_) {
      return null;
    }
  }

  /// Reads a helper message aloud with the phone's own voice.
  Future<void> speak(String text, String language) async {
    try {
      await _channel.invokeMethod<void>('speak', {
        'text': text,
        'language': language,
      });
    } catch (_) {
      // The message is still shown on screen.
    }
  }

  /// One event per deliberate shake of the phone. Listen only while needed.
  Stream<void> shakes() => _shakeChannel.receiveBroadcastStream().map((_) {});
}

final deviceChannelProvider = Provider<DeviceChannel>(
  (ref) => const DeviceChannel(),
);
