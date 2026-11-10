import 'dart:async';
import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../services/api/question_api_service.dart';
import '../services/audio/audio_playback_service.dart';
import '../services/audio/audio_recording_service.dart';
import 'backend_auth_controller.dart';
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
  final int recordingSeconds;
  const VoiceQuestionState({
    required this.status,
    this.language = 'en',
    this.message,
    this.transcript,
    this.answer,
    this.sessionId,
    this.recordingSeconds = 0,
  });
  VoiceQuestionState copyWith({
    VoiceQuestionStatus? status,
    String? language,
    String? message,
    String? transcript,
    String? answer,
    String? sessionId,
    int? recordingSeconds,
  }) => VoiceQuestionState(
    status: status ?? this.status,
    language: language ?? this.language,
    message: message,
    transcript: transcript ?? this.transcript,
    answer: answer ?? this.answer,
    sessionId: sessionId ?? this.sessionId,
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
    if ((language == 'en' || language == 'fr') &&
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
      await _recorder.start();
      _requestId = const Uuid().v4();
      state = VoiceQuestionState(
        status: VoiceQuestionStatus.recording,
        language: state.language,
        sessionId: session,
        recordingSeconds: 0,
        message: 'Recording. Tap Stop Recording when you finish.',
      );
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
      state = state.copyWith(
        status: VoiceQuestionStatus.permissionDenied,
        message: error.message,
      );
    } finally {
      _busy = false;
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
    } on AudioRecordingException catch (error) {
      state = state.copyWith(
        status: VoiceQuestionStatus.uploadFailed,
        message: error.message,
      );
    } finally {
      _busy = false;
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
      state = state.copyWith(
        status: VoiceQuestionStatus.processing,
        message: 'Processing your question...',
      );
      await _pollResult(accepted.questionId);
    } on QuestionApiException catch (error) {
      state = state.copyWith(
        status: VoiceQuestionStatus.uploadFailed,
        message: error.message,
      );
    } finally {
      _busy = false;
    }
  }

  Future<void> _pollResult(String questionId) async {
    var retryDelay = const Duration(seconds: 2);
    while (true) {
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
            'generating' => 'Analyzing the selected camera evidence. Keep the phone pointed at the scene...',
            'synthesizing' => 'Preparing the spoken answer...',
            _ => 'Question recognized. Processing the visual answer...',
          };
          state = state.copyWith(
            status: VoiceQuestionStatus.processing,
            transcript: result.transcript,
            message: stageMessage,
          );
        }
        if (result.isCompleted) {
          state = state.copyWith(
            status: VoiceQuestionStatus.answerReady,
            transcript: result.transcript,
            answer: result.answerText,
            message: result.audioUrl == null
                ? 'Answer ready. Audio is not available.'
                : 'Answer ready.',
          );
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
    state = state.copyWith(
      status: VoiceQuestionStatus.processing,
      message: 'Reconnected. Checking the saved answer...',
    );
    try {
      await _pollResult(questionId);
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
      if (result.audioUrl == null) {
        throw const QuestionApiException('Answer audio is not available.');
      }
      final url = result.audioUrl!.startsWith('http')
          ? result.audioUrl!
          : '${ref.read(runtimeConnectionConfigProvider).backendBaseUrl}${result.audioUrl!}';
      state = state.copyWith(
        status: VoiceQuestionStatus.playing,
        message: 'Playing answer.',
      );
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
    } finally {
      _busy = false;
    }
  }

  Future<void> stopPlayback() async {
    await _player.stop();
    if (state.answer != null) {
      state = state.copyWith(
        status: VoiceQuestionStatus.answerReady,
        message: 'Answer playback stopped.',
      );
    }
  }

  Future<void> cancel() async {
    _limitTimer?.cancel();
    _recordingTimer?.cancel();
    await _recorder.cancel();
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
