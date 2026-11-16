import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/app_language_controller.dart';
import '../app/app_localizations.dart';
import '../state/runtime_connection_config_controller.dart';
import 'connection_setup_screen.dart';

class SettingsScreen extends ConsumerWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final connection = ref.watch(runtimeConnectionConfigProvider);
    final locale = ref.watch(appLanguageProvider);
    final strings = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(strings.get('settings'))),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            Text(
              strings.get('settings'),
              style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
            ),
            SizedBox(height: 24),
            ListTile(
              leading: Icon(Icons.wifi),
              title: Text(strings.get('connection')),
              subtitle: Text(
                connection.isComplete
                    ? connection.backendBaseUrl
                    : strings.get('pairPhone'),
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
              leading: const Icon(Icons.language),
              title: Text(strings.get('language')),
              subtitle: DropdownButtonFormField<String>(
                key: ValueKey(locale.languageCode),
                initialValue: locale.languageCode,
                decoration: InputDecoration(
                  labelText: strings.get('language'),
                  border: const OutlineInputBorder(),
                ),
                items: [
                  DropdownMenuItem(
                    value: 'en',
                    child: Text(strings.get('english')),
                  ),
                  DropdownMenuItem(
                    value: 'fr',
                    child: Text(strings.get('french')),
                  ),
                ],
                onChanged: (value) {
                  if (value != null) {
                    ref.read(appLanguageProvider.notifier).setLanguage(value);
                  }
                },
              ),
            ),
            Divider(),
            ListTile(
              leading: Icon(Icons.accessibility_new),
              title: Text(strings.get('accessibility')),
              subtitle: Text(strings.get('accessibilityHelp')),
            ),
            Divider(),
            ListTile(
              leading: Icon(Icons.info_outline),
              title: Text(strings.get('about')),
              subtitle: Text('VISIONASSIST — Initial application version'),
            ),
          ],
        ),
      ),
    );
  }
}
