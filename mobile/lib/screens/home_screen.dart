import 'package:flutter/material.dart';

import 'camera_session_screen.dart';
import 'voice_question_screen.dart';
import 'settings_screen.dart';

import '../widgets/primary_button.dart';
import '../widgets/connection_indicator.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('VISIONASSIST'),
        actions: [
          IconButton(
            tooltip: 'Open Settings',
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
                  const Text(
                    'Your Visual Assistant',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 24),
                  ),

                  const SizedBox(height: 12),

                  // Description
                  const Text(
                    'Describe your surroundings through voice.',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 18),
                  ),

                  const SizedBox(height: 32),

                  // Reusable Primary Button
                  PrimaryButton(
                    label: 'Start Camera',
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
                  const Center(child: ConnectionIndicator(isConnected: false)),

                  const SizedBox(height: 24),

                  // Voice Question Button
                  OutlinedButton.icon(
                    icon: const Icon(Icons.mic),
                    label: const Text('Voice Question'),
                    onPressed: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => const VoiceQuestionScreen(),
                        ),
                      );
                    },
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
