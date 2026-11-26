import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:livekit_client/livekit_client.dart';

import '../app/app_localizations.dart';
import '../app/app_theme.dart';
import '../state/backend_auth_controller.dart';
import '../state/session_lifecycle_controller.dart';
import '../state/voice_question_controller.dart';
import '../widgets/signal_widgets.dart';

/// "0:07" style clock for the recording timer.
String _clock(int seconds) {
  final minutes = seconds ~/ 60;
  final remainder = seconds % 60;
  return '$minutes:${remainder.toString().padLeft(2, '0')}';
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

    final status = state.status;
    final recording = status == VoiceQuestionStatus.recording;
    // An upload that failed after a real recording can be sent again; a
    // failure before anything was recorded (no session yet) cannot.
    final recorded =
        status == VoiceQuestionStatus.recorded ||
        (status == VoiceQuestionStatus.uploadFailed && state.sessionId != null);
    final thinking =
        status == VoiceQuestionStatus.uploading ||
        status == VoiceQuestionStatus.processing ||
        status == VoiceQuestionStatus.authenticationRequired;
    final hasAnswer = state.answer != null;
    final failed =
        status == VoiceQuestionStatus.processingFailed ||
        status == VoiceQuestionStatus.permissionDenied ||
        (status == VoiceQuestionStatus.uploadFailed && state.sessionId == null);

    Future<void> askAnother() async {
      if (status == VoiceQuestionStatus.playing) {
        await controller.stopPlayback();
      }
      await controller.cancel();
    }

    final Widget content;
    if (hasAnswer && !recording && !recorded && !thinking) {
      content = _AnswerView(
        state: state,
        strings: strings,
        onReplay: status == VoiceQuestionStatus.playing
            ? null
            : controller.playAnswer,
        onStop: controller.stopPlayback,
        onAskAnother: () => unawaited(askAnother()),
      );
    } else {
      content = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 8, 24, 0),
            child: _MiniPreview(
              track: session.videoTrack,
              strings: strings,
              noSession: session.sessionId == null,
            ),
          ),
          Expanded(
            child: SignalFillScroll(
              padding: const EdgeInsets.fromLTRB(24, 16, 24, 24),
              spacing: 14,
              children: [
                if (!thinking)
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(
                          strings.get('languageSelection'),
                          style: const TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w700,
                            color: Color(0xFFB4BCC8),
                          ),
                        ),
                      ),
                      SignalChoice(
                        groupLabel: strings.get('languageSelection'),
                        selected: state.language,
                        onChanged: recording ? null : controller.setLanguage,
                        options: [
                          SignalChoiceOption(
                            value: 'auto',
                            label: strings.get('autoShort'),
                            semanticLabel: strings.get('languageAutoSelected'),
                          ),
                          SignalChoiceOption(
                            value: 'en',
                            label: strings.get('englishShort'),
                            semanticLabel: strings.get('english'),
                          ),
                          SignalChoiceOption(
                            value: 'fr',
                            label: strings.get('frenchShort'),
                            semanticLabel: strings.get('french'),
                          ),
                        ],
                      ),
                    ],
                  ),
                if (thinking && state.transcript != null)
                  SignalAskedBubble(
                    caption: strings.get('youAsked'),
                    text: state.transcript!,
                  ),
                if (state.message != null && (recorded || failed))
                  _MessageCard(
                    text: _localizedQuestionMessage(state.message!, strings),
                  ),
                const Spacer(),
                if (thinking)
                  _ThinkingView(
                    strings: strings,
                    state: state,
                    showResume:
                        status == VoiceQuestionStatus.authenticationRequired &&
                        auth.status == BackendAuthStatus.signedIn,
                    onResume: controller.resumeChecking,
                  )
                else if (recorded)
                  _RecordedCard(strings: strings, seconds: state.recordingSeconds)
                else
                  _RecordControl(
                    recording: recording,
                    seconds: state.recordingSeconds,
                    strings: strings,
                    onPressed: recording
                        ? controller.stopRecording
                        : controller.startRecording,
                  ),
                if (!recording &&
                    !recorded &&
                    !thinking &&
                    state.message != null &&
                    !failed &&
                    status != VoiceQuestionStatus.cancelled &&
                    status != VoiceQuestionStatus.idle)
                  _MessageCard(
                    text: _localizedQuestionMessage(state.message!, strings),
                  ),
                const Spacer(),
                if (recording)
                  SignalTextButton(
                    label: strings.get('cancel'),
                    icon: Icons.close_rounded,
                    onPressed: controller.cancel,
                  ),
                if (recorded) ...[
                  SignalPrimaryButton(
                    key: const Key('submit-question-button'),
                    label: strings.get('sendQuestion'),
                    icon: Icons.send_rounded,
                    onPressed: controller.submit,
                  ),
                  SignalSecondaryButton(
                    label: strings.get('discardRecord'),
                    icon: Icons.refresh_rounded,
                    onPressed: controller.cancel,
                  ),
                ],
              ],
            ),
          ),
        ],
      );
    }

    return Scaffold(
      appBar: AppBar(title: Text(strings.get('askQuestion'))),
      body: SafeArea(child: content),
    );
  }
}

class _MiniPreview extends StatelessWidget {
  const _MiniPreview({
    required this.track,
    required this.strings,
    required this.noSession,
  });

  final LocalVideoTrack? track;
  final AppLocalizations strings;
  final bool noSession;

  @override
  Widget build(BuildContext context) {
    final track = this.track;
    return SizedBox(
      height: 150,
      child: track == null
          ? SignalCameraPlaceholder(
              radius: 22,
              child: Text(
                noSession
                    ? strings.get('noSession')
                    : strings.get('cameraPaused'),
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 15, color: Color(0xFFA7AFBB)),
              ),
            )
          : Semantics(
              label: strings.get('previewDuringQuestion'),
              image: true,
              child: ClipRRect(
                borderRadius: BorderRadius.circular(22),
                child: ColoredBox(
                  color: Colors.black,
                  child: Stack(
                    fit: StackFit.expand,
                    children: [
                      VideoTrackRenderer(track, fit: VideoViewFit.cover),
                      Positioned(
                        left: 12,
                        top: 12,
                        child: ExcludeSemantics(
                          child: SignalLivePill(
                            label: strings.get('liveBadge'),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
    );
  }
}

class _RecordControl extends StatelessWidget {
  const _RecordControl({
    required this.recording,
    required this.seconds,
    required this.strings,
    required this.onPressed,
  });

  final bool recording;
  final int seconds;
  final AppLocalizations strings;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final progress = strings
        .get('recordingProgress')
        .replaceFirst('{time}', _clock(seconds));
    return Column(
      children: [
        SignalRoundButton(
          key: const Key('record-button'),
          icon: recording ? Icons.stop_rounded : Icons.mic_rounded,
          semanticLabel: recording
              ? strings.get('stopRecording')
              : strings.get('startRecording'),
          ringColor: recording ? AppColors.violet : const Color(0xFF7E8BFF),
          onPressed: onPressed,
        ),
        const SizedBox(height: 18),
        if (recording)
          Semantics(
            label: progress,
            excludeSemantics: true,
            child: Text.rich(
              TextSpan(
                text: '${_clock(seconds)} ',
                style: const TextStyle(
                  fontSize: 34,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: AppColors.text,
                ),
                children: const [
                  TextSpan(
                    text: '/ 0:30',
                    style: TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w400,
                      letterSpacing: 0,
                      color: Color(0xFF8E97A4),
                    ),
                  ),
                ],
              ),
            ),
          )
        else
          Text(
            strings.get('tapToAsk'),
            textAlign: TextAlign.center,
            style: const TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              color: AppColors.text,
            ),
          ),
        const SizedBox(height: 6),
        Text(
          recording ? strings.get('listeningTap') : strings.get('askHint'),
          textAlign: TextAlign.center,
          style: TextStyle(
            fontSize: recording ? 17 : 15,
            height: 1.45,
            color: recording
                ? const Color(0xFFDCC4FF)
                : const Color(0xFFA7AFBB),
          ),
        ),
      ],
    );
  }
}

class _RecordedCard extends StatelessWidget {
  const _RecordedCard({required this.strings, required this.seconds});

  final AppLocalizations strings;
  final int seconds;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      key: const Key('recording-ready-confirmation'),
      liveRegion: true,
      child: SignalCard(
        padding: const EdgeInsets.all(22),
        child: Row(
          children: [
            const SignalIconTile(
              icon: Icons.check_rounded,
              size: 56,
              iconSize: 28,
              color: AppColors.cyan,
              background: Color(0xFF122329),
              circle: true,
            ),
            const SizedBox(width: 16),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    strings.get('questionRecordedTitle'),
                    style: const TextStyle(
                      fontSize: 20,
                      fontWeight: FontWeight.w700,
                      color: AppColors.text,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    strings
                        .get('readyToSend')
                        .replaceFirst('{time}', _clock(seconds)),
                    style: const TextStyle(
                      fontSize: 15,
                      color: Color(0xFFA7AFBB),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ThinkingView extends StatelessWidget {
  const _ThinkingView({
    required this.strings,
    required this.state,
    required this.showResume,
    required this.onResume,
  });

  final AppLocalizations strings;
  final VoiceQuestionState state;
  final bool showResume;
  final VoidCallback onResume;

  @override
  Widget build(BuildContext context) {
    final authProblem =
        state.status == VoiceQuestionStatus.authenticationRequired;
    Widget dot(Color color, double opacity) => Container(
      width: 16,
      height: 16,
      margin: const EdgeInsets.symmetric(horizontal: 6),
      decoration: BoxDecoration(
        color: color.withValues(alpha: opacity),
        shape: BoxShape.circle,
      ),
    );
    return Column(
      spacing: 14,
      children: [
        ExcludeSemantics(
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              dot(const Color(0xFFA24DFF), 1),
              dot(const Color(0xFF7E8BFF), 0.75),
              dot(const Color(0xFF5ED4FF), 0.5),
            ],
          ),
        ),
        const SizedBox(height: 4),
        Semantics(
          liveRegion: true,
          child: Text(
            authProblem && state.message != null
                ? state.message!
                : strings.get('thinkingTitle'),
            key: authProblem ? const Key('voice-status-message') : null,
            textAlign: TextAlign.center,
            style: const TextStyle(
              fontSize: 20,
              height: 1.3,
              fontWeight: FontWeight.w700,
              color: AppColors.text,
            ),
          ),
        ),
        if (!authProblem)
          Text(
            strings.get('thinkingHint'),
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 15, color: Color(0xFFA7AFBB)),
          ),
        if (showResume)
          SignalPrimaryButton(
            key: const Key('resume-question-check-button'),
            label: strings.get('resumeChecking'),
            icon: Icons.refresh_rounded,
            onPressed: onResume,
          ),
      ],
    );
  }
}

class _MessageCard extends StatelessWidget {
  const _MessageCard({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: const Color(0xFF2A1719),
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: const Color(0xFF5A2A2E)),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Icon(
              Icons.error_outline_rounded,
              color: Color(0xFFFF9B9B),
              size: 22,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                text,
                key: const Key('voice-status-message'),
                style: const TextStyle(
                  fontSize: 16,
                  height: 1.4,
                  color: AppColors.text,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _AnswerView extends StatelessWidget {
  const _AnswerView({
    required this.state,
    required this.strings,
    required this.onReplay,
    required this.onStop,
    required this.onAskAnother,
  });

  final VoiceQuestionState state;
  final AppLocalizations strings;
  final VoidCallback? onReplay;
  final VoidCallback onStop;
  final VoidCallback onAskAnother;

  @override
  Widget build(BuildContext context) {
    final playing = state.status == VoiceQuestionStatus.playing;
    final playbackFailed = state.status == VoiceQuestionStatus.playbackFailed;
    return SignalFillScroll(
      children: [
        if (state.transcript != null)
          SignalAskedBubble(
            caption: strings.get('youAsked'),
            text: state.transcript!,
          ),
        SignalCard(
          padding: const EdgeInsets.all(22),
          borderColor: const Color(0xFF3E2F66),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 14,
            children: [
              if (state.answerIsUncertain)
                SignalChip(
                  label: strings.get('notSure'),
                  icon: Icons.warning_amber_rounded,
                  foreground: const Color(0xFFF5C46B),
                  background: const Color(0xFF2E2512),
                ),
              Text(
                strings.get('answerCaption'),
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 0.8,
                  color: AppColors.cyan,
                ),
              ),
              Semantics(
                liveRegion: true,
                child: Text(
                  state.answer!,
                  style: const TextStyle(
                    fontSize: 24,
                    height: 1.35,
                    fontWeight: FontWeight.w700,
                    color: AppColors.text,
                  ),
                ),
              ),
              if (playing)
                Row(
                  children: [
                    const Icon(
                      Icons.volume_up_rounded,
                      size: 20,
                      color: AppColors.cyan,
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        strings.get('readingAloud'),
                        style: const TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w700,
                          color: Color(0xFF9FE4F5),
                        ),
                      ),
                    ),
                    TextButton.icon(
                      style: TextButton.styleFrom(
                        foregroundColor: AppColors.text,
                      ),
                      onPressed: onStop,
                      icon: const Icon(Icons.stop_rounded, size: 20),
                      label: Text(strings.get('stopShort')),
                    ),
                  ],
                ),
              if (playbackFailed && state.message != null)
                Text(
                  _localizedQuestionMessage(state.message!, strings),
                  style: const TextStyle(
                    fontSize: 15,
                    color: Color(0xFFFF9B9B),
                  ),
                ),
            ],
          ),
        ),
        const Spacer(),
        SignalPrimaryButton(
          label: strings.get('replayAnswer'),
          icon: Icons.volume_up_rounded,
          onPressed: onReplay,
        ),
        SignalSecondaryButton(
          label: strings.get('askAnother'),
          icon: Icons.mic_rounded,
          onPressed: onAskAnother,
        ),
      ],
    );
  }
}
