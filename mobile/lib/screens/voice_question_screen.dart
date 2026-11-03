import 'package:flutter/material.dart';

class VoiceQuestionScreen extends StatelessWidget {
  const VoiceQuestionScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Voice Question')),
      body: const SafeArea(
        child: Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(Icons.mic_off, size: 72),
                SizedBox(height: 20),
                Text(
                  'Voice Question',
                  style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
                ),
                SizedBox(height: 16),
                Text(
                  'Placeholder: Voice recording is not available yet.',
                  textAlign: TextAlign.center,
                ),
                SizedBox(height: 12),
                Text(
                  'No question has been recorded.',
                  textAlign: TextAlign.center,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
