import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/app_language_controller.dart';
import '../app/app_localizations.dart';
import '../app/app_theme.dart';
import '../state/runtime_connection_config_controller.dart';
import '../widgets/signal_widgets.dart';
import 'connection_setup_screen.dart';

class SettingsScreen extends ConsumerWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final connection = ref.watch(runtimeConnectionConfigProvider);
    final locale = ref.watch(appLanguageProvider);
    final strings = AppLocalizations.of(context);

    void showAbout() {
      showDialog<void>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: Text(strings.get('about')),
          content: Text(
            strings.get('assistiveDisclaimer'),
            style: const TextStyle(fontSize: 17, height: 1.45),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: Text(strings.get('ok')),
            ),
          ],
        ),
      );
    }

    return Scaffold(
      appBar: AppBar(title: Text(strings.get('settings'))),
      body: SafeArea(
        child: SignalFillScroll(
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 28),
          children: [
            _Group(
              children: [
                _SettingRow(
                  icon: Icons.wifi_rounded,
                  title: strings.get('connection'),
                  subtitle: connection.isComplete
                      ? strings.get('pairedChip')
                      : strings.get('pairPhone'),
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const ConnectionSetupScreen(),
                    ),
                  ),
                ),
              ],
            ),
            SignalCard(
              padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      const SignalIconTile(icon: Icons.language_rounded),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Text(
                          strings.get('appLanguage'),
                          style: const TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w700,
                            color: AppColors.text,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  SignalChoice(
                    groupLabel: strings.get('language'),
                    selected: locale.languageCode,
                    options: [
                      SignalChoiceOption(
                        value: 'en',
                        label: strings.get('english'),
                        semanticLabel: strings.get('english'),
                      ),
                      SignalChoiceOption(
                        value: 'fr',
                        label: strings.get('french'),
                        semanticLabel: strings.get('french'),
                      ),
                    ],
                    onChanged: (value) =>
                        ref.read(appLanguageProvider.notifier).setLanguage(value),
                  ),
                ],
              ),
            ),
            _Group(
              children: [
                _SettingRow(
                  icon: Icons.accessibility_new_rounded,
                  title: strings.get('accessibility'),
                  subtitle: strings.get('accessibilityShort'),
                ),
                _SettingRow(
                  icon: Icons.vibration_rounded,
                  title: strings.get('shakeToAsk'),
                  subtitle: strings.get('shakeToAskHelp'),
                ),
                _SettingRow(
                  icon: Icons.info_outline_rounded,
                  title: strings.get('about'),
                  subtitle: strings.get('aboutShort'),
                  onTap: showAbout,
                ),
              ],
            ),
            const Spacer(),
            Text(
              strings.get('privacyNote'),
              textAlign: TextAlign.center,
              style: const TextStyle(
                fontSize: 14,
                height: 1.45,
                color: Color(0xFF8E97A4),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Group extends StatelessWidget {
  const _Group({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Container(
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        color: AppColors.panel,
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: AppColors.line),
      ),
      child: Column(
        children: [
          for (var i = 0; i < children.length; i++) ...[
            if (i > 0) const Divider(height: 1, color: AppColors.line),
            children[i],
          ],
        ],
      ),
    );
  }
}

class _SettingRow extends StatelessWidget {
  const _SettingRow({
    required this.icon,
    required this.title,
    required this.subtitle,
    this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.transparent,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 72),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 16),
            child: Row(
              children: [
                SignalIconTile(icon: icon),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        style: const TextStyle(
                          fontSize: 18,
                          fontWeight: FontWeight.w700,
                          color: AppColors.text,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        subtitle,
                        style: const TextStyle(
                          fontSize: 15,
                          height: 1.35,
                          color: Color(0xFFA7AFBB),
                        ),
                      ),
                    ],
                  ),
                ),
                if (onTap != null)
                  const Icon(
                    Icons.chevron_right_rounded,
                    color: Color(0xFF7D8694),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
