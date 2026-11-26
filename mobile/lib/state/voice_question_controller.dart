import 'dart:async';
import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../services/api/question_api_service.dart';
import '../services/audio/audio_playback_service.dart';
import '../services/audio/audio_recording_service.dart';
import '../services/device/device_channel.dart';
import 'backend_auth_controller.dart';
import 'helper_call_controller.dart';
import 'runtime_connection_config_controller.dart';
import 'session_lifecycle_controller.dart';

enum VoiceQuestionStatus {
  idle,
  recording,
  recorded,
  uploading,
  processing,
  authenticationRequired,
  answerReady,
  uncertain,
  playing,
  completed,
  permissionDenied,
  uploadFailed,
  processingFailed,
  playbackFailed,
  cancelled,
}

class VoiceQuestionState {
  final VoiceQuestionStatus status;
  final String language;
  final String? message;
  final String? transcript;
  final String? answer;
  final String? sessionId;
  final bool answerIsUncertain;
  final List<String> evidenceFrameIds;
  final int recordingSeconds;
  const VoiceQuestionState({
    required this.status,
    this.language = 'en',
    this.message,
    this.transcript,
    this.answer,
    this.sessionId,
    this.answerIsUncertain = false,
    this.evidenceFrameIds = const [],
    this.recordingSeconds = 0,
  });
  VoiceQuestionState copyWith({
    VoiceQuestionStatus? status,
    String? language,
    String? message,
    String? transcript,
    String? answer,
    String? sessionId,
    bool? answerIsUncertain,
    List<String>? evidenceFrameIds,
    int? recordingSeconds,
  }) => VoiceQuestionState(
    status: status ?? this.status,
    language: language ?? this.language,
    message: message,
    transcript: transcript ?? this.transcript,
    answer: answer ?? this.answer,
    sessionId: sessionId ?? this.sessionId,
    answerIsUncertain: answerIsUncertain ?? this.answerIsUncertain,
    evidenceFrameIds: evidenceFrameIds ?? this.evidenceFrameIds,
    recordingSeconds: recordingSeconds ?? this.recordingSeconds,
  );
}

final audioRecordingServiceProvider = Provider<AudioRecordingService>((ref) {
  final service = AudioRecordingService();
  ref.onDispose(service.dispose);
  return service;
});
final audioPlaybackServiceProvider = Provider<AudioPlaybackService>((ref) {
  final service = AudioPlaybackService();
  ref.onDispose(service.dispose);
  return service;
});

class VoiceQuestionController extends Notifier<VoiceQuestionState> {
  late final AudioRecordingService _recorder;
  late final AudioPlaybackService _player;
  late final QuestionApiService _api;
  File? _audioFile;
  String? _requestId;
  String? _questionId;
  Timer? _limitTimer;
  Timer? _recordingTimer;
  Timer? _pollTimer;
  bool _busy = false;
  int _operationEpoch = 0;
  final Set<String> _autoPlaybackStartedQuestionIds = <String>{};

  @override
  VoiceQuestionState build() {
    _recorder = ref.read(audioRecordingServiceProvider);
    _player = ref.read(audioPlaybackServiceProvider);
    _api = ref.read(questionApiServiceProvider);
    ref.onDispose(() {
      _limitTimer?.cancel();
      _recordingTimer?.cancel();
      _pollTimer?.cancel();
      unawaited(_recorder.cancel());
    });
    return const VoiceQuestionState(status: VoiceQuestionStatus.idle);
  }

  void setLanguage(String language) {
    if ((language == 'auto' || language == 'en' || language == 'fr') &&
        state.status != VoiceQuestionStatus.recording) {
      state = state.copyWith(language: language, message: null);
    }
  }

  String? get _token =>
      ref.read(backendAuthControllerProvider.notifier).validAccessToken;
  String? get _sessionId {
    final session = ref.read(sessionLifecycleControllerProvider);
    return session.status == SessionLifecycleStatus.streaming ||
            session.status == SessionLifecycleStatus.stopped
        ? session.sessionId
        : null;
  }

  Future<String?> _confirmActiveSession() async {
    final sessionController = ref.read(
      sessionLifecycleControllerProvider.notifier,
    );
    await sessionController.refreshBackendStatus();
    final session = ref.read(sessionLifecycleControllerProvider);
    if (session.status != SessionLifecycleStatus.streaming ||
        session.backendStatus != 'active') {
      return null;
    }
    return session.sessionId;
  }

  Future<void> startRecording() async {
    if (_busy || state.status == VoiceQuestionStatus.recording) return;
    final session = _sessionId;
    if (session == null) {
      state = state.copyWith(
        status: VoiceQuestionStatus.uploadFailed,
        message: 'Start a camera session before asking a question.',
      );
      return;
    }
    _busy = true;
    try {
      // Silence the helper call so only the user's question is recorded.
      await _pauseHelperCall();
      await _recorder.start();
      _requestId = const Uuid().v4();
      state = VoiceQuestionState(
        status: VoiceQuestionStatus.recording,
        language: state.language,
        sessionId: session,
        recordingSeconds: 0,
        message: 'Recording. Tap Stop Recording when you finish.',
      );
      _vibrate(Haptics.recordingStarted);
      _limitTimer?.cancel();
      _limitTimer = Timer(const Duration(seconds: 30), stopRecording);
      _recordingTimer?.cancel();
      _recordingTimer = Timer.periodic(const Duration(seconds: 1), (_) {
        if (state.status != VoiceQuestionStatus.recording) {
          _recordingTimer?.cancel();
          return;
        }
        state = state.copyWith(recordingSeconds: state.recordingSeconds + 1);
      });
    } on AudioRecordingException catch (error) {
      unawaited(_resumeHelperCall());
      state = state.copyWith(
        status: VoiceQuestionStatus.permissionDenied,
        message: error.message,
      );
    } catch (_) {
      // Any other start failure behaves as before, with the call restored.
      unawaited(_resumeHelperCall());
      rethrow;
    } finally {
      _busy = false;
    }
  }

  /// Best-effort vibration; never affects the question flow.
  void _vibrate(List<int> pattern) {
    try {
      unawaited(ref.read(deviceChannelProvider).vibrate(pattern));
    } catch (_) {
      // No vibration available.
    }
  }

  Future<void> _pauseHelperCall() async {
    try {
      await ref.read(helperCallControllerProvider.notifier).pauseForQuestion();
    } catch (_) {
      // The question is recorded even if the call cannot be paused.
    }
  }

  Future<void> _resumeHelperCall() async {
    try {
      await ref
          .read(helperCallControllerProvider.notifier)
          .resumeAfterQuestion();
    } catch (_) {
      // The question flow continues even if the call cannot resume.
    }
  }

  Future<void> stopRecording() async {
    if (_busy || state.status != VoiceQuestionStatus.recording) return;
    _busy = true;
    _limitTimer?.cancel();
    _recordingTimer?.cancel();
    try {
      _audioFile = await _recorder.stopAndValidate();
      state = state.copyWith(
        status: VoiceQuestionStatus.recorded,
        message: 'Recording ready to submit.',
      );
      _vibrate(Haptics.recordingStopped);
    } on AudioRecordingException catch (error) {
      state = state.copyWith(
        status: VoiceQuestionStatus.uploadFailed,
        message: error.message,
      );
    } finally {
      _busy = false;
      // The microphone is free again: restore the helper call.
      unawaited(_resumeHelperCall());
    }
  }

  Future<void> submit() async {
    final file = _audioFile;
    final token = _token;
    final session = state.sessionId;
    if (_busy ||
        file == null ||
        token == null ||
        session == null ||
        _requestId == null) {
      state = state.copyWith(
        status: VoiceQuestionStatus.uploadFailed,
        message: 'A signed-in active session and recording are required.',
      );
      return;
    }
    _busy = true;
    final operation = ++_operationEpoch;
    state = state.copyWith(
      status: VoiceQuestionStatus.uploading,
      message: 'Confirming the active camera session...',
    );
    try {
      final confirmedSession = await _confirmActiveSession();
      if (confirmedSession != session) {
        state = state.copyWith(
          status: VoiceQuestionStatus.uploadFailed,
          message: 'The camera is live, but the backend has not activated the session yet. The vision worker must receive a camera frame before questions can be uploaded.',
        );
        return;
      }
      state = state.copyWith(
        status: VoiceQuestionStatus.uploading,
        message: 'Uploading your question...',
      );
      final accepted = await _api.upload(
        token: token,
        sessionId: session,
        language: state.language,
        clientRequestId: _requestId!,
        audio: file,
      );
      await _recorder.delete(file);
      _audioFile = null;
      _questionId = accepted.questionId;
      if (accepted.sessionId != session ||
          accepted.language != state.language) {
        state = state.copyWith(
          status: VoiceQuestionStatus.processingFailed,
          message: 'The backend accepted a question for a different session or language.',
        );
        return;
      }
      state = state.copyWith(
        status: VoiceQuestionStatus.processing,
        message: 'Processing your question...',
      );
      await _pollResult(
        accepted.questionId,
        sessionId: session,
        operation: operation,
      );
    } on QuestionApiException catch (error) {
      state = state.copyWith(
        status: VoiceQuestionStatus.uploadFailed,
        message: error.message,
      );
    } finally {
      _busy = false;
    }
  }

  bool _isCurrentOperation(int operation, String sessionId) {
    final session = ref.read(sessionLifecycleControllerProvider);
    return operation == _operationEpoch &&
        session.sessionId == sessionId &&
        session.backendStatus != 'stopping' &&
        session.backendStatus != 'stopped' &&
        session.backendStatus != 'failed';
  }

  Future<void> _pollResult(
    String questionId, {
    required String sessionId,
    required int operation,
  }) async {
    var retryDelay = const Duration(seconds: 2);
    while (true) {
      if (!_isCurrentOperation(operation, sessionId)) {
        if (operation == _operationEpoch) {
          state = state.copyWith(
            status: VoiceQuestionStatus.cancelled,
            message:
                'Question checking stopped because its camera session ended.',
          );
        }
        return;
      }
      final token = _token;
      if (token == null) {
        ref.read(backendAuthControllerProvider.notifier).signOut();
        state = state.copyWith(
          status: VoiceQuestionStatus.authenticationRequired,
          message: 'Sign-in is required to continue checking this question. Go back, sign in, then return here and resume.',
        );
        return;
      }
      try {
        final result = await _api.status(token: token, questionId: questionId);
        if (!_isCurrentOperation(operation, sessionId)) return;
        if (result.questionId != questionId || result.sessionId != sessionId) {
          state = state.copyWith(
            status: VoiceQuestionStatus.processingFailed,
            message: 'The backend returned a result for a different session.',
          );
          return;
        }
        retryDelay = const Duration(seconds: 2);
        if (result.isTerminalFailure) {
          state = state.copyWith(
            status: VoiceQuestionStatus.processingFailed,
            message: result.errorMessage ?? 'Question processing failed.',
          );
          return;
        }
        // Speech-to-text is useful on its own and may complete before the
        // optional evidence/answer stages. Surface the genuine transcript as
        // soon as the backend persists it; never fabricate an answer while
        // those later services are still working or unavailable.
        if (result.transcript != null) {
          final stageMessage = switch (result.status) {
            'queued' => 'Question received. Waiting for speech recognition...',
            'transcribing' =>
              'Listening to your recording and recognizing the question...',
            'retrieving' =>
              'Question recognized. Searching recent camera evidence...',
            'generating' => 'Analyzing saved camera evidence...',
            'synthesizing' => 'Preparing the spoken answer...',
            _ => 'Question recognized. Processing the visual answer...',
          };
          state = state.copyWith(
            language: result.language,
            status: VoiceQuestionStatus.processing,
            transcript: result.transcript,
            message: stageMessage,
          );
        }
        if (result.isCompleted) {
          state = state.copyWith(
            language: result.language,
            status: result.isUncertain
                ? VoiceQuestionStatus.uncertain
                : VoiceQuestionStatus.answerReady,
            transcript: result.transcript,
            answer: result.answerText,
            answerIsUncertain: result.isUncertain,
            evidenceFrameIds: result.evidenceFrameIds,
            message: result.audioUrl == null
                ? 'Answer ready. Audio is not available.'
                : 'Answer ready.',
          );
          _vibrate(Haptics.answerReady);
          final audioUrl = result.audioUrl;
          if (audioUrl != null &&
              _autoPlaybackStartedQuestionIds.add(questionId) &&
              _isCurrentOperation(operation, sessionId)) {
            await _playAnswerAudio(audioUrl, token);
          }
          return;
        }
      } on QuestionApiException catch (error) {
        if (error.statusCode == 401) {
          ref.read(backendAuthControllerProvider.notifier).signOut();
          state = state.copyWith(
            status: VoiceQuestionStatus.authenticationRequired,
            message: 'Your sign-in was rejected while checking this question. Go back, sign in again, then return here and resume.',
          );
          return;
        }
        // Brief Wi-Fi/API interruptions should not discard a submitted
        // question. Keep polling and tell the user we are reconnecting.
        state = state.copyWith(
          status: VoiceQuestionStatus.processing,
          message:
              'Connection interrupted. Reconnecting to check your question...',
        );
        retryDelay = Duration(
          seconds: (retryDelay.inSeconds * 2).clamp(2, 30).toInt(),
        );
      }
      await Future<void>.delayed(retryDelay);
    }
  }

  Future<void> resumeChecking() async {
    final questionId = _questionId;
    if (_busy || questionId == null || _token == null) return;
    _busy = true;
    final sessionId = state.sessionId;
    if (sessionId == null) {
      _busy = false;
      return;
    }
    final operation = ++_operationEpoch;
    state = state.copyWith(
      status: VoiceQuestionStatus.processing,
      message: 'Reconnected. Checking the saved answer...',
    );
    try {
      await _pollResult(questionId, sessionId: sessionId, operation: operation);
    } finally {
      _busy = false;
    }
  }

  Future<void> playAnswer() async {
    final token = _token;
    final id = _questionId;
    if (_busy || token == null || id == null) return;
    _busy = true;
    try {
      final result = await _api.status(token: token, questionId: id);
      if (result.sessionId != state.sessionId || !result.isCompleted) {
        throw const QuestionApiException(
          'This answer is no longer available for the active camera session.',
        );
      }
      if (result.audioUrl == null) {
        throw const QuestionApiException('Answer audio is not available.');
      }
      await _playAnswerAudio(result.audioUrl!, token);
    } catch (error) {
      state = state.copyWith(
        status: VoiceQuestionStatus.playbackFailed,
        message: error is QuestionApiException
            ? error.message
            : 'Unable to play answer audio.',
      );
    } finally {
      _busy = false;
    }
  }

  Future<void> _playAnswerAudio(String audioUrl, String token) async {
    final url = audioUrl.startsWith('http')
        ? audioUrl
        : '${ref.read(runtimeConnectionConfigProvider).backendBaseUrl}$audioUrl';
    state = state.copyWith(
      status: VoiceQuestionStatus.playing,
      message: 'Playing answer.',
    );
    try {
      await _player.play(url, token);
      state = state.copyWith(
        status: VoiceQuestionStatus.completed,
        message: 'Answer playback completed.',
      );
    } catch (error) {
      state = state.copyWith(
        status: VoiceQuestionStatus.playbackFailed,
        message: error is QuestionApiException
            ? error.message
            : 'Unable to play answer audio.',
      );
    }
  }

  Future<void> stopPlayback() async {
    await _player.stop();
    if (state.answer != null) {
      state = state.copyWith(
        status: state.answerIsUncertain
            ? VoiceQuestionStatus.uncertain
            : VoiceQuestionStatus.answerReady,
        message: 'Answer playback stopped.',
      );
    }
  }

  Future<void> cancel() async {
    _operationEpoch++;
    _limitTimer?.cancel();
    _recordingTimer?.cancel();
    await _recorder.cancel();
    unawaited(_resumeHelperCall());
    final file = _audioFile;
    if (file != null) await _recorder.delete(file);
    _audioFile = null;
    _requestId = null;
    state = VoiceQuestionState(
      status: VoiceQuestionStatus.cancelled,
      language: state.language,
      message: 'Recording cancelled.',
    );
  }
}

final voiceQuestionControllerProvider =
    NotifierProvider<VoiceQuestionController, VoiceQuestionState>(
      VoiceQuestionController.new,
    );
