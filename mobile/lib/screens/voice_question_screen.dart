import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:livekit_client/livekit_client.dart';

import '../app/app_localizations.dart';
import '../app/app_theme.dart';
import '../state/backend_auth_controller.dart';
import '../state/voice_question_controller.dart';
import '../state/session_lifecycle_controller.dart';

String _recordingClock(int seconds) {
  final minutes = seconds ~/ 60;
  final remainder = seconds % 60;
  return '${minutes.toString().padLeft(2, '0')}:${remainder.toString().padLeft(2, '0')}';
}

String _statusLabel(VoiceQuestionStatus status, AppLocalizations strings) {
  return switch (status) {
    VoiceQuestionStatus.idle => strings.get('idle'),
    VoiceQuestionStatus.recording => strings.get('questionRecording'),
    VoiceQuestionStatus.recorded => strings.get('questionRecorded'),
    VoiceQuestionStatus.uploading => strings.get('questionUploading'),
    VoiceQuestionStatus.processing => strings.get('questionProcessing'),
    VoiceQuestionStatus.answerReady ||
    VoiceQuestionStatus.uncertain => strings.get('questionAnswerReady'),
    VoiceQuestionStatus.playing => strings.get('questionPlaying'),
    VoiceQuestionStatus.completed => strings.get('questionCompleted'),
    VoiceQuestionStatus.playbackFailed => strings.get('questionAnswerReady'),
    VoiceQuestionStatus.permissionDenied => strings.get('permissionDenied'),
    VoiceQuestionStatus.authenticationRequired => strings.get('signIn'),
    VoiceQuestionStatus.cancelled => strings.get('questionCancelled'),
    VoiceQuestionStatus.uploadFailed ||
    VoiceQuestionStatus.processingFailed => strings.get('questionFailed'),
  };
}

String _localizedQuestionMessage(String message, AppLocalizations strings) =>
    switch (message) {
      'Start a camera session before asking a question.' => strings.get(
        'startSessionFirst',
      ),
      'A signed-in active session and recording are required.' => strings.get(
        'activeSessionRecordingRequired',
      ),
      'Microphone permission is required to record a question.' => strings.get(
        'microphonePermissionError',
      ),
      'Unable to play answer audio.' => strings.get('audioUnavailable'),
      _ => message,
    };

class VoiceQuestionScreen extends ConsumerWidget {
  const VoiceQuestionScreen({super.key});
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(voiceQuestionControllerProvider);
    final strings = AppLocalizations.of(context);
    final session = ref.watch(sessionLifecycleControllerProvider);
    final auth = ref.watch(backendAuthControllerProvider);
    final controller = ref.read(voiceQuestionControllerProvider.notifier);
    final recording = state.status == VoiceQuestionStatus.recording;
    final recorded =
        state.status == VoiceQuestionStatus.recorded ||
        state.status == VoiceQuestionStatus.uploadFailed;
    final answer = state.answer != null;
    return Scaffold(
      appBar: AppBar(title: Text(strings.get('voiceQuestionTitle'))),
      body: SafeArea(
        child: SingleChildScrollView(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  strings.get('askQuestion'),
                  style: Theme.of(context).textTheme.headlineLarge,
                ),
                const SizedBox(height: 8),
                Text(
                  session.sessionId == null
                      ? strings.get('noSession')
                      : strings
                            .get('session')
                            .replaceFirst('{id}', session.sessionId!),
                ),
                if (session.videoTrack != null) ...[
                  const SizedBox(height: 12),
                  Semantics(
                    label: strings.get('previewDuringQuestion'),
                    child: AspectRatio(
                      aspectRatio: 16 / 9,
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(12),
                        child: VideoTrackRenderer(session.videoTrack!),
                      ),
                    ),
                  ),
                ],
                const SizedBox(height: 16),
                Semantics(
                  container: true,
                  label: strings.get('languageSelection'),
                  child: SegmentedButton<String>(
                    segments: [
                      ButtonSegment(
                        value: 'auto',
                        label: Text(strings.get('auto')),
                      ),
                      ButtonSegment(
                        value: 'en',
                        label: Text(strings.get('english')),
                      ),
                      ButtonSegment(
                        value: 'fr',
                        label: Text(strings.get('french')),
                      ),
                    ],
                    selected: {state.language},
                    onSelectionChanged: recording
                        ? null
                        : (value) => controller.setLanguage(value.first),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text(strings.get('autoLanguageHelp')),
                ),
                const SizedBox(height: 20),
                Semantics(
                  liveRegion:
                      state.message == null &&
                      state.status != VoiceQuestionStatus.recording &&
                      state.status != VoiceQuestionStatus.playing,
                  excludeSemantics: true,
                  child: Text(
                    strings
                        .get('processingStatus')
                        .replaceFirst(
                          '{status}',
                          _statusLabel(state.status, strings),
                        ),
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                ),
                if (state.message != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Semantics(
                      liveRegion: true,
                      child: Text(
                        _localizedQuestionMessage(state.message!, strings),
                        key: const Key('voice-status-message'),
                      ),
                    ),
                  ),
                if (state.status ==
                        VoiceQuestionStatus.authenticationRequired &&
                    auth.status == BackendAuthStatus.signedIn)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: ElevatedButton.icon(
                      key: const Key('resume-question-check-button'),
                      icon: const Icon(Icons.refresh),
                      label: Text(strings.get('resumeChecking')),
                      onPressed: controller.resumeChecking,
                    ),
                  ),
                if (recording) ...[
                  const SizedBox(height: 16),
                  Semantics(
                    label: strings
                        .get('recordingProgress')
                        .replaceFirst(
                          '{time}',
                          _recordingClock(state.recordingSeconds),
                        ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(
                          strings
                              .get('recordingProgress')
                              .replaceFirst(
                                '{time}',
                                _recordingClock(state.recordingSeconds),
                              ),
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        const SizedBox(height: 8),
                        LinearProgressIndicator(
                          value:
                              state.recordingSeconds.clamp(0, 30).toDouble() /
                              30,
                          minHeight: 8,
                          borderRadius: BorderRadius.circular(4),
                        ),
                      ],
                    ),
                  ),
                ],
                const SizedBox(height: 16),
                SizedBox(
                  height: 84,
                  child: ElevatedButton.icon(
                    key: const Key('record-button'),
                    icon: Icon(recording ? Icons.stop : Icons.mic, size: 30),
                    label: Text(
                      recording
                          ? strings.get('stopRecording')
                          : strings.get('startRecording'),
                      style: const TextStyle(fontSize: 22),
                    ),
                    onPressed: recording
                        ? controller.stopRecording
                        : controller.startRecording,
                  ),
                ),
                if (recorded)
                  Container(
                    key: const Key('recording-ready-confirmation'),
                    margin: const EdgeInsets.only(top: 12),
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: Theme.of(context).colorScheme.secondaryContainer,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Row(
                      children: [
                        const Icon(Icons.check_circle),
                        const SizedBox(width: 8),
                        Expanded(child: Text(strings.get('recordingCaptured'))),
                      ],
                    ),
                  ),
                if (recorded)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: ElevatedButton.icon(
                      key: const Key('submit-question-button'),
                      icon: const Icon(Icons.send),
                      label: Text(strings.get('submitQuestion')),
                      onPressed: controller.submit,
                    ),
                  ),
                if (recording || recorded)
                  TextButton.icon(
                    icon: const Icon(Icons.cancel),
                    label: Text(strings.get('cancelRecording')),
                    onPressed: controller.cancel,
                  ),
                if (state.transcript != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 20),
                    child: Text(
                      strings
                          .get('recognizedQuestion')
                          .replaceFirst('{text}', state.transcript!),
                    ),
                  ),
                if (state.answer != null)
                  Container(
                    margin: const EdgeInsets.only(top: 12),
                    padding: const EdgeInsets.all(18),
                    decoration: BoxDecoration(
                      color: AppColors.panel,
                      borderRadius: BorderRadius.circular(20),
                      border: Border.all(color: AppColors.violetLine, width: 1.5),
                    ),
                    child: Text(
                      strings
                          .get('answer')
                          .replaceFirst('{text}', state.answer!),
                      style: const TextStyle(
                        fontSize: 22,
                        height: 1.3,
                        fontWeight: FontWeight.w700,
                        color: AppColors.text,
                      ),
                    ),
                  ),
                if (state.answerIsUncertain)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      strings.get('uncertainty'),
                      style: const TextStyle(color: AppColors.violet),
                    ),
                  ),
                if (state.evidenceFrameIds.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      strings
                          .get('evidenceFrames')
                          .replaceFirst(
                            '{ids}',
                            state.evidenceFrameIds.join(', '),
                          ),
                    ),
                  ),
                if (answer)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: ElevatedButton.icon(
                      icon: const Icon(Icons.play_arrow),
                      label: Text(
                        state.status == VoiceQuestionStatus.completed
                            ? strings.get('replayAnswer')
                            : strings.get('playAnswer'),
                      ),
                      onPressed: state.status == VoiceQuestionStatus.playing
                          ? null
                          : controller.playAnswer,
                    ),
                  ),
                if (state.status == VoiceQuestionStatus.playing)
                  TextButton.icon(
                    icon: const Icon(Icons.stop),
                    label: Text(strings.get('stopAnswer')),
                    onPressed: controller.stopPlayback,
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
