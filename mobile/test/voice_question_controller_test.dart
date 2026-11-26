import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:visionassist/services/device/device_channel.dart';
import 'package:visionassist/state/helper_call_controller.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:visionassist/models/question_answer.dart';
import 'package:visionassist/services/api/question_api_service.dart';
import 'package:visionassist/services/audio/audio_playback_service.dart';
import 'package:visionassist/services/audio/audio_recording_service.dart';
import 'package:visionassist/state/backend_auth_controller.dart';
import 'package:visionassist/state/session_lifecycle_controller.dart';
import 'package:visionassist/state/voice_question_controller.dart';

const _sessionId = 'session-1';
const _questionId = 'question-1';

class _FakeSessionController extends SessionLifecycleController {
  @override
  SessionLifecycleViewState build() => const SessionLifecycleViewState(
    status: SessionLifecycleStatus.streaming,
    sessionId: _sessionId,
    backendStatus: 'active',
  );

  @override
  Future<void> refreshBackendStatus() async {}
}

class _FakeAuthController extends BackendAuthController {
  @override
  BackendAuthState build() => BackendAuthState(
    status: BackendAuthStatus.signedIn,
    expiresAt: DateTime.now().toUtc().add(const Duration(hours: 1)),
  );

  @override
  String? get validAccessToken => 'test-token';
}

class _FakeRecorder implements AudioRecordingService {
  @override
  Future<void> start() async {}

  @override
  Future<File> stopAndValidate() async => File('unused-test-recording.wav');

  @override
  Future<void> delete(File file) async {}

  @override
  Future<void> cancel() async {}

  @override
  Future<void> dispose() async {}
}

class _FakePlayer implements AudioPlaybackService {
  String? playedUrl;
  String? playedToken;

  @override
  Future<void> play(String url, String token) async {
    playedUrl = url;
    playedToken = token;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakeQuestionApi implements QuestionApiService {
  @override
  Future<QuestionAccepted> upload({
    required String token,
    required String sessionId,
    required String language,
    required String clientRequestId,
    required File audio,
  }) async => const QuestionAccepted(
    questionId: _questionId,
    sessionId: _sessionId,
    status: 'queued',
    language: 'en',
  );

  @override
  Future<QuestionResult> status({
    required String token,
    required String questionId,
  }) async => const QuestionResult(
    questionId: _questionId,
    sessionId: _sessionId,
    status: 'completed',
    language: 'en',
    transcript: 'What is in front of me?',
    answerText: 'A chair is visible.',
    uncertain: false,
    evidenceFrameIds: ['frame-1'],
    audioUrl: '/api/v1/questions/question-1/audio',
  );
}

void main() {
  test('automatically plays a completed answer once', () async {
    final player = _FakePlayer();
    final container = ProviderContainer(
      overrides: [
        sessionLifecycleControllerProvider.overrideWith(
          _FakeSessionController.new,
        ),
        backendAuthControllerProvider.overrideWith(_FakeAuthController.new),
        audioRecordingServiceProvider.overrideWithValue(_FakeRecorder()),
        audioPlaybackServiceProvider.overrideWithValue(player),
        questionApiServiceProvider.overrideWithValue(_FakeQuestionApi()),
      ],
    );
    addTearDown(container.dispose);

    final controller = container.read(voiceQuestionControllerProvider.notifier);
    await controller.startRecording();
    await controller.stopRecording();
    await controller.submit();

    expect(player.playedUrl, endsWith('/api/v1/questions/question-1/audio'));
    expect(player.playedToken, 'test-token');
    expect(
      container.read(voiceQuestionControllerProvider).status,
      VoiceQuestionStatus.completed,
    );
  });

  test('recording a question pauses the helper call and restores it', () async {
    final container = ProviderContainer(
      overrides: [
        sessionLifecycleControllerProvider.overrideWith(
          _FakeSessionController.new,
        ),
        backendAuthControllerProvider.overrideWith(_FakeAuthController.new),
        audioRecordingServiceProvider.overrideWithValue(_FakeRecorder()),
        audioPlaybackServiceProvider.overrideWithValue(_FakePlayer()),
        questionApiServiceProvider.overrideWithValue(_FakeQuestionApi()),
        helperCallControllerProvider.overrideWith(_FakeHelperCall.new),
      ],
    );
    addTearDown(container.dispose);

    final call =
        container.read(helperCallControllerProvider.notifier) as _FakeHelperCall;
    final controller = container.read(voiceQuestionControllerProvider.notifier);
    await controller.startRecording();
    expect(call.events, ['pause']);
    await controller.stopRecording();
    await Future<void>.delayed(Duration.zero);
    expect(call.events, ['pause', 'resume']);
  });

  test('recording and the answer each have their own vibration', () async {
    final device = _FakeDevice();
    final container = ProviderContainer(
      overrides: [
        sessionLifecycleControllerProvider.overrideWith(
          _FakeSessionController.new,
        ),
        backendAuthControllerProvider.overrideWith(_FakeAuthController.new),
        audioRecordingServiceProvider.overrideWithValue(_FakeRecorder()),
        audioPlaybackServiceProvider.overrideWithValue(_FakePlayer()),
        questionApiServiceProvider.overrideWithValue(_FakeQuestionApi()),
        helperCallControllerProvider.overrideWith(_FakeHelperCall.new),
        deviceChannelProvider.overrideWithValue(device),
      ],
    );
    addTearDown(container.dispose);

    final controller = container.read(voiceQuestionControllerProvider.notifier);
    await controller.startRecording();
    await controller.stopRecording();
    await controller.submit();
    expect(device.vibrations, [
      Haptics.recordingStarted,
      Haptics.recordingStopped,
      Haptics.answerReady,
    ]);
  });
}

class _FakeHelperCall extends HelperCallController {
  final events = <String>[];

  @override
  HelperCallState build() => const HelperCallState();

  @override
  Future<void> pauseForQuestion() async => events.add('pause');

  @override
  Future<void> resumeAfterQuestion() async => events.add('resume');
}

class _FakeDevice extends DeviceChannel {
  final vibrations = <List<int>>[];

  @override
  Future<void> vibrate(List<int> pattern) async => vibrations.add(pattern);
}
