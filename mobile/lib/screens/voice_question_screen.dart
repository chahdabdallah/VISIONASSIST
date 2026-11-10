import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:livekit_client/livekit_client.dart';

import '../state/backend_auth_controller.dart';
import '../state/voice_question_controller.dart';
import '../state/session_lifecycle_controller.dart';

String _recordingClock(int seconds) {
  final minutes = seconds ~/ 60;
  final remainder = seconds % 60;
  return '${minutes.toString().padLeft(2, '0')}:${remainder.toString().padLeft(2, '0')}';
}

class VoiceQuestionScreen extends ConsumerWidget {
  const VoiceQuestionScreen({super.key});
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(voiceQuestionControllerProvider);
    final session = ref.watch(sessionLifecycleControllerProvider);
    final auth = ref.watch(backendAuthControllerProvider);
    final controller = ref.read(voiceQuestionControllerProvider.notifier);
    final recording = state.status == VoiceQuestionStatus.recording;
    final recorded =
        state.status == VoiceQuestionStatus.recorded ||
        state.status == VoiceQuestionStatus.uploadFailed;
    final answer = state.answer != null;
    return Scaffold(
      appBar: AppBar(title: const Text('Voice Question')),
      body: SafeArea(
        child: SingleChildScrollView(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  'Ask a question',
                  style: Theme.of(context).textTheme.headlineLarge,
                ),
                const SizedBox(height: 8),
                Text(
                  session.sessionId == null
                      ? 'No active camera session available.'
                      : 'Session: ${session.sessionId}',
                ),
                if (session.videoTrack != null) ...[
                  const SizedBox(height: 12),
                  Semantics(
                    label: 'Live camera preview while processing the question',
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
                SegmentedButton<String>(
                  segments: const [
                    ButtonSegment(value: 'en', label: Text('English')),
                    ButtonSegment(value: 'fr', label: Text('Français')),
                  ],
                  selected: {state.language},
                  onSelectionChanged: recording
                      ? null
                      : (value) => controller.setLanguage(value.first),
                ),
                const SizedBox(height: 20),
                Semantics(
                  liveRegion: true,
                  child: Text(
                    'Status: ${state.status.name}',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                ),
                if (state.message != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      state.message!,
                      key: const Key('voice-status-message'),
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
                      label: const Text('Resume Checking'),
                      onPressed: controller.resumeChecking,
                    ),
                  ),
                if (recording) ...[
                  const SizedBox(height: 16),
                  Semantics(
                    liveRegion: true,
                    label:
                        'Recording time ${_recordingClock(state.recordingSeconds)} of 30 seconds',
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(
                          'Recording time: ${_recordingClock(state.recordingSeconds)} / 00:30',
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
                ElevatedButton.icon(
                  key: const Key('record-button'),
                  icon: Icon(recording ? Icons.stop : Icons.mic),
                  label: Text(recording ? 'Stop Recording' : 'Start Recording'),
                  onPressed: recording
                      ? controller.stopRecording
                      : controller.startRecording,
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
                    child: const Row(
                      children: [
                        Icon(Icons.check_circle),
                        SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            'Recording captured and ready to submit.',
                          ),
                        ),
                      ],
                    ),
                  ),
                if (recorded)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: ElevatedButton.icon(
                      key: const Key('submit-question-button'),
                      icon: const Icon(Icons.send),
                      label: const Text('Submit Question'),
                      onPressed: controller.submit,
                    ),
                  ),
                if (recording || recorded)
                  TextButton.icon(
                    icon: const Icon(Icons.cancel),
                    label: const Text('Cancel Recording'),
                    onPressed: controller.cancel,
                  ),
                if (state.transcript != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 20),
                    child: Text('Recognized question: ${state.transcript}'),
                  ),
                if (state.answer != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: Text(
                      'Answer: ${state.answer}',
                      style: Theme.of(context).textTheme.bodyLarge,
                    ),
                  ),
                if (answer)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: ElevatedButton.icon(
                      icon: const Icon(Icons.play_arrow),
                      label: const Text('Play Answer'),
                      onPressed: controller.playAnswer,
                    ),
                  ),
                if (state.status == VoiceQuestionStatus.playing)
                  TextButton.icon(
                    icon: const Icon(Icons.stop),
                    label: const Text('Stop Answer'),
                    onPressed: controller.stopPlayback,
                  ),
                if (answer)
                  TextButton.icon(
                    icon: const Icon(Icons.replay),
                    label: const Text('Replay Answer'),
                    onPressed: controller.playAnswer,
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
