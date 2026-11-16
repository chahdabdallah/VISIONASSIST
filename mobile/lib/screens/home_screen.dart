import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/app_localizations.dart';
import '../state/session_lifecycle_controller.dart';
import 'camera_session_screen.dart';
import 'voice_question_screen.dart';
import 'settings_screen.dart';

import '../widgets/primary_button.dart';
import '../widgets/connection_indicator.dart';

class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final strings = AppLocalizations.of(context);
    final session = ref.watch(sessionLifecycleControllerProvider);
    final isConnected = session.status == SessionLifecycleStatus.streaming;
    final connectionLabel = switch (session.status) {
      SessionLifecycleStatus.streaming => strings.get('connected'),
      SessionLifecycleStatus.reconnecting ||
      SessionLifecycleStatus.connecting => strings.get('reconnecting'),
      SessionLifecycleStatus.error => strings.get('connectionFailed'),
      _ => strings.get('notConnected'),
    };
    return Scaffold(
      appBar: AppBar(
        title: const Text('VISIONASSIST'),
        actions: [
          IconButton(
            tooltip: strings.get('openSettings'),
            icon: const Icon(Icons.settings),
            onPressed: () {
              Navigator.push(
                context,
                MaterialPageRoute(builder: (_) => const SettingsScreen()),
              );
            },
          ),
        ],
      ),

      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Center(
            child: SingleChildScrollView(
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // VISIONASSIST Logo
                  const Icon(
                    Icons.visibility,
                    size: 80,
                    color: Color(0xFF164A8A),
                    semanticLabel: 'VISIONASSIST logo',
                  ),

                  const SizedBox(height: 24),

                  // Application Name
                  const Text(
                    'VISIONASSIST',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 32, fontWeight: FontWeight.bold),
                  ),

                  const SizedBox(height: 12),

                  // Subtitle
                  Text(
                    strings.get('yourVisualAssistant'),
                    textAlign: TextAlign.center,
                    style: const TextStyle(fontSize: 24),
                  ),

                  const SizedBox(height: 12),

                  // Description
                  Text(
                    strings.get('describeSurroundings'),
                    textAlign: TextAlign.center,
                    style: const TextStyle(fontSize: 18),
                  ),

                  const SizedBox(height: 32),

                  // Reusable Primary Button
                  PrimaryButton(
                    label: strings.get('startCamera'),
                    icon: Icons.camera_alt,
                    onPressed: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => const CameraSessionScreen(),
                        ),
                      );
                    },
                  ),

                  const SizedBox(height: 24),

                  // Reusable Connection Indicator
                  Center(
                    child: ConnectionIndicator(
                      isConnected: isConnected,
                      statusOverride: connectionLabel,
                    ),
                  ),

                  const SizedBox(height: 24),

                  // Voice Question Button
                  OutlinedButton.icon(
                    icon: const Icon(Icons.mic),
                    label: Text(strings.get('voiceQuestion')),
                    onPressed: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => const VoiceQuestionScreen(),
                        ),
                      );
                    },
                  ),
                  const SizedBox(height: 24),
                  Semantics(
                    label: strings.get('assistiveDisclaimer'),
                    excludeSemantics: true,
                    child: Text(
                      strings.get('assistiveDisclaimer'),
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
