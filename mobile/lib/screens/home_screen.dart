import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/app_localizations.dart';
import '../app/app_theme.dart';
import '../state/runtime_connection_config_controller.dart';
import '../widgets/signal_widgets.dart';
import 'camera_session_screen.dart';
import 'connection_setup_screen.dart';
import 'settings_screen.dart';

class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final strings = AppLocalizations.of(context);
    final paired = ref.watch(runtimeConnectionConfigProvider).isComplete;

    void open(Widget screen) {
      Navigator.push(context, MaterialPageRoute(builder: (_) => screen));
    }

    return Scaffold(
      body: SafeArea(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 8, 12, 0),
              child: SizedBox(
                height: 64,
                child: Row(
                  children: [
                    const SignalMark(size: 32),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Semantics(
                        header: true,
                        child: const Text(
                          'VISIONASSIST',
                          style: TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w700,
                            letterSpacing: 2.9,
                            color: AppColors.text,
                          ),
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: strings.get('openSettings'),
                      icon: const Icon(Icons.tune_rounded, size: 26),
                      onPressed: () => open(const SettingsScreen()),
                    ),
                  ],
                ),
              ),
            ),
            Expanded(
              child: SignalFillScroll(
                spacing: 14,
                children: [
                  const SizedBox(height: 4),
                  const Center(child: _SonarHero()),
                  const SizedBox(height: 4),
                  Text(
                    strings.get('yourVisualAssistant'),
                    textAlign: TextAlign.center,
                    style: const TextStyle(
                      fontSize: 34,
                      height: 1.1,
                      fontWeight: FontWeight.w700,
                      color: AppColors.text,
                    ),
                  ),
                  Text(
                    strings.get('appTagline'),
                    textAlign: TextAlign.center,
                    style: const TextStyle(
                      fontSize: 18,
                      height: 1.45,
                      color: Color(0xFFB4BCC8),
                    ),
                  ),
                  Center(
                    child: paired
                        ? SignalChip(
                            label: strings.get('pairedChip'),
                            foreground: const Color(0xFF9FE4F5),
                            background: const Color(0xFF122329),
                            dotColor: AppColors.cyan,
                          )
                        : Semantics(
                            button: true,
                            child: InkWell(
                              borderRadius: BorderRadius.circular(18),
                              onTap: () => open(const ConnectionSetupScreen()),
                              child: SignalChip(
                                label: strings.get('notPairedChip'),
                                foreground: const Color(0xFFF5C46B),
                                background: const Color(0xFF2E2512),
                                dotColor: const Color(0xFFF5C46B),
                              ),
                            ),
                          ),
                  ),
                  const Spacer(),
                  SignalPrimaryButton(
                    label: strings.get('startCamera'),
                    icon: Icons.videocam_rounded,
                    onPressed: () => open(const CameraSessionScreen()),
                  ),
                  Semantics(
                    label: strings.get('assistiveDisclaimer'),
                    excludeSemantics: true,
                    child: Text(
                      strings.get('shortDisclaimer'),
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        fontSize: 14,
                        height: 1.45,
                        color: Color(0xFF8E97A4),
                      ),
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

/// Sonar rings around the eye: the VISIONASSIST hero mark (decorative).
class _SonarHero extends StatelessWidget {
  const _SonarHero();

  @override
  Widget build(BuildContext context) {
    Widget ring(double inset, Color color, double opacity) => Positioned.fill(
      left: inset,
      top: inset,
      right: inset,
      bottom: inset,
      child: DecoratedBox(
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          border: Border.all(
            color: color.withValues(alpha: opacity),
            width: 2,
          ),
        ),
      ),
    );

    Widget dot(double left, double top, double size, Color color) =>
        Positioned(
          left: left,
          top: top,
          child: Container(
            width: size,
            height: size,
            decoration: BoxDecoration(color: color, shape: BoxShape.circle),
          ),
        );

    return ExcludeSemantics(
      child: SizedBox(
        width: 250,
        height: 250,
        child: Stack(
          children: [
            ring(0, AppColors.cyan, 0.14),
            ring(32, const Color(0xFF7E8BFF), 0.28),
            ring(64, AppColors.violet, 0.5),
            Positioned.fill(
              left: 88,
              top: 88,
              right: 88,
              bottom: 88,
              child: Container(
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: AppColors.gradient,
                  boxShadow: [
                    BoxShadow(
                      color: const Color(0xFF7E8BFF).withValues(alpha: 0.45),
                      blurRadius: 60,
                    ),
                  ],
                ),
                child: const Icon(
                  Icons.visibility_outlined,
                  size: 34,
                  color: AppColors.ink,
                ),
              ),
            ),
            dot(198, 46, 10, AppColors.cyan),
            dot(40, 170, 8, AppColors.violet),
          ],
        ),
      ),
    );
  }
}
