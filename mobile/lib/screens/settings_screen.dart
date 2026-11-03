import 'package:flutter/material.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Settings')),
      body: const SafeArea(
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
