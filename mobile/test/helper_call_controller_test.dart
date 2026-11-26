import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:visionassist/services/device/device_channel.dart';
import 'package:visionassist/services/streaming/livekit_streaming_service.dart';
import 'package:visionassist/state/helper_call_controller.dart';
import 'package:visionassist/state/session_lifecycle_controller.dart';

/// Simulates the LiveKit microphone without a real room.
class _FakeCallService extends LiveKitStreamingService {
  bool micOn = false;
  bool paused = false;
  bool willResume = false;
  bool helperOn = false;
  String? failWith;

  @override
  bool get microphoneEnabled => micOn;

  @override
  bool get pausedForQuestion => paused;

  @override
  bool get microphoneWillResume => willResume;

  @override
  bool get helperMicrophoneOn => helperOn;

  @override
  Future<void> setMicrophoneEnabled(bool enabled) async {
    if (failWith != null) throw StateError(failWith!);
    micOn = enabled;
    onCallChanged?.call();
  }

  @override
  Future<void> pauseCallForQuestion() async {
    paused = true;
    willResume = micOn;
    micOn = false;
    onCallChanged?.call();
  }

  @override
  Future<void> resumeCallAfterQuestion() async {
    paused = false;
    micOn = willResume;
    willResume = false;
    onCallChanged?.call();
  }
}

/// Records vibrations and speech instead of using the phone.
class _FakeDevice extends DeviceChannel {
  final vibrations = <List<int>>[];
  final spoken = <String>[];

  @override
  Future<void> vibrate(List<int> pattern) async => vibrations.add(pattern);

  @override
  Future<void> speak(String text, String language) async =>
      spoken.add('$language:$text');
}

void main() {
  late _FakeCallService service;
  late _FakeDevice device;
  late ProviderContainer container;

  setUp(() {
    service = _FakeCallService();
    device = _FakeDevice();
    container = ProviderContainer(
      overrides: [
        sessionLiveKitServiceProvider.overrideWithValue(service),
        deviceChannelProvider.overrideWithValue(device),
      ],
    );
  });
  tearDown(() => container.dispose());

  test('the microphone starts muted and toggles on and off', () async {
    final controller = container.read(helperCallControllerProvider.notifier);
    expect(container.read(helperCallControllerProvider).microphoneOn, isFalse);

    await controller.toggleMicrophone();
    expect(container.read(helperCallControllerProvider).microphoneOn, isTrue);

    await controller.toggleMicrophone();
    expect(container.read(helperCallControllerProvider).microphoneOn, isFalse);
  });

  test('a question pauses an open microphone and restores it afterwards', () async {
    final controller = container.read(helperCallControllerProvider.notifier);
    await controller.toggleMicrophone();

    await controller.pauseForQuestion();
    var state = container.read(helperCallControllerProvider);
    expect(state.pausedForQuestion, isTrue);
    expect(state.microphoneOn, isFalse);
    expect(state.microphoneWillResume, isTrue);

    await controller.resumeAfterQuestion();
    state = container.read(helperCallControllerProvider);
    expect(state.pausedForQuestion, isFalse);
    expect(state.microphoneOn, isTrue);
  });

  test('a refused microphone shows a message instead of crashing', () async {
    service.failWith =
        'Microphone permission is required to talk to your helper.';
    await container.read(helperCallControllerProvider.notifier).toggleMicrophone();
    final state = container.read(helperCallControllerProvider);
    expect(state.microphoneOn, isFalse);
    expect(state.busy, isFalse);
    expect(state.errorMessage, contains('Microphone permission'));
  });

  test('a helper message is shown, read aloud and felt', () async {
    container.read(helperCallControllerProvider);
    service.onHelperMessage!('Turn left at the door.', 'en');
    final state = container.read(helperCallControllerProvider);
    expect(state.helperMessage, 'Turn left at the door.');
    expect(device.spoken, ['en:Turn left at the door.']);
    expect(device.vibrations, [Haptics.helper]);
  });

  test('the phone vibrates once when the helper starts talking', () async {
    container.read(helperCallControllerProvider);
    service.helperOn = true;
    service.onCallChanged!();
    service.onCallChanged!();
    expect(device.vibrations, [Haptics.helper]);
  });
}
