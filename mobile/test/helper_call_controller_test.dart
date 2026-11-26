import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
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

void main() {
  late _FakeCallService service;
  late ProviderContainer container;

  setUp(() {
    service = _FakeCallService();
    container = ProviderContainer(
      overrides: [sessionLiveKitServiceProvider.overrideWithValue(service)],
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
}
