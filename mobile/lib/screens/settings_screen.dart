import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../state/runtime_connection_config_controller.dart';
import 'connection_setup_screen.dart';

class SettingsScreen extends ConsumerWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final connection = ref.watch(runtimeConnectionConfigProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Settings')),
      body: SafeArea(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Settings',
                style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
              ),
              SizedBox(height: 24),
              ListTile(
                leading: Icon(Icons.wifi),
                title: Text('Connection'),
                subtitle: Text(
                  connection.isComplete
                      ? connection.backendBaseUrl
                      : 'Pair this phone with the dashboard',
                ),
                trailing: Icon(Icons.chevron_right),
                onTap: () {
                  Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const ConnectionSetupScreen(),
                    ),
                  );
                },
              ),
              Divider(),
              ListTile(
                leading: Icon(Icons.language),
                title: Text('Language'),
                subtitle: Text('Placeholder: Language selection coming soon'),
              ),
              Divider(),
              ListTile(
                leading: Icon(Icons.accessibility_new),
                title: Text('Accessibility'),
                subtitle: Text(
                  'Placeholder: Accessibility settings coming soon',
                ),
              ),
              Divider(),
              ListTile(
                leading: Icon(Icons.info_outline),
                title: Text('About'),
                subtitle: Text('VISIONASSIST — Initial application version'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
