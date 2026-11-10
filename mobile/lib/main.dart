import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:visionassist/app/app_theme.dart';
import 'package:visionassist/config/runtime_connection_config.dart';
import 'package:visionassist/screens/home_screen.dart';
import 'package:visionassist/state/runtime_connection_config_controller.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final initialConfig = await const RuntimeConnectionConfigStore().load();

  runApp(
    ProviderScope(
      overrides: [
        runtimeConnectionConfigProvider.overrideWith(
          () => RuntimeConnectionConfigController(initialConfig),
        ),
      ],
      child: const VisionAssistApp(),
    ),
  );
}

class VisionAssistApp extends StatelessWidget {
  const VisionAssistApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'VISIONASSIST',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      home: const HomeScreen(),
    );
  }
}
