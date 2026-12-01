import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:visionassist/app/app_theme.dart';
import 'package:visionassist/app/app_language_controller.dart';
import 'package:visionassist/app/app_localizations.dart';
import 'package:visionassist/config/runtime_connection_config.dart';
import 'package:visionassist/screens/home_screen.dart';
import 'package:visionassist/state/runtime_connection_config_controller.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final initialConfig = await const RuntimeConnectionConfigStore().load();
  final initialLocale = await AppLanguageController.loadSavedLocale();

  runApp(
    ProviderScope(
      overrides: [
        runtimeConnectionConfigProvider.overrideWith(
          () => RuntimeConnectionConfigController(initialConfig),
        ),
        appLanguageProvider.overrideWith(
          () => AppLanguageController(initialLocale),
        ),
      ],
      child: const VisionAssistApp(),
    ),
  );
}

class VisionAssistApp extends ConsumerWidget {
  const VisionAssistApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final locale = ref.watch(appLanguageProvider);
    return MaterialApp(
      title: 'VISIONASSIST',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      locale: locale,
      supportedLocales: const [Locale('en'), Locale('fr')],
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: const HomeScreen(),
    );
  }
}
