import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../app/app_localizations.dart';
import '../app/app_theme.dart';
import '../state/session_lifecycle_controller.dart';
import 'camera_session_screen.dart';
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
            icon: const Icon(Icons.tune),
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
          padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
          child: Center(
            child: SingleChildScrollView(
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // VISIONASSIST logo: sonar rings around a lens.
                  Center(
                    child: Semantics(
                      label: 'VISIONASSIST logo',
                      image: true,
                      excludeSemantics: true,
                      child: const SizedBox(
                        width: 200,
                        height: 200,
                        child: CustomPaint(painter: _SonarPainter()),
                      ),
                    ),
                  ),

                  const SizedBox(height: 20),

                  // Application Name
                  const Text(
                    'VISIONASSIST',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 30,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 4,
                      color: AppColors.text,
                    ),
                  ),

                  const SizedBox(height: 10),

                  // Subtitle in the signature gradient.
                  ShaderMask(
                    blendMode: BlendMode.srcIn,
                    shaderCallback: (bounds) =>
                        AppColors.textGradient.createShader(bounds),
                    child: Text(
                      strings.get('yourVisualAssistant'),
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        fontSize: 26,
                        fontWeight: FontWeight.w700,
                        color: Colors.white,
                      ),
                    ),
                  ),

                  const SizedBox(height: 10),

                  // Description
                  Text(
                    strings.get('describeSurroundings'),
                    textAlign: TextAlign.center,
                    style: const TextStyle(fontSize: 18, color: AppColors.soft),
                  ),

                  const SizedBox(height: 32),

                  // Reusable Primary Button (gradient through the theme).
                  SizedBox(
                    height: 72,
                    child: PrimaryButton(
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

/// Static "sonar" mark: gradient rings fading outward around a lens.
class _SonarPainter extends CustomPainter {
  const _SonarPainter();

  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    final radius = size.shortestSide / 2;
    final rect = Offset.zero & size;
    final shader = AppColors.gradient.createShader(rect);

    // Soft glow behind the mark.
    canvas.drawCircle(
      center,
      radius,
      Paint()
        ..shader = RadialGradient(
          colors: [
            const Color(0xFF7E8BFF).withValues(alpha: 0.28),
            const Color(0xFF7E8BFF).withValues(alpha: 0.0),
          ],
        ).createShader(Rect.fromCircle(center: center, radius: radius)),
    );

    // Outer rings, fading.
    for (var i = 0; i < 3; i++) {
      final ringRadius = radius * (0.95 - i * 0.17);
      canvas.drawCircle(
        center,
        ringRadius,
        Paint()
          ..shader = shader
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2
          ..color = Colors.white.withValues(alpha: 0.25 + i * 0.2),
      );
    }

    // The lens: two arcs above, a dimmer one below, and a pupil.
    final arcPaint = Paint()
      ..shader = shader
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeWidth = radius * 0.08;
    final outer = Rect.fromCircle(center: center, radius: radius * 0.38);
    final inner = Rect.fromCircle(center: center, radius: radius * 0.21);
    canvas.drawArc(outer, math.pi, math.pi, false, arcPaint);
    canvas.drawArc(inner, math.pi, math.pi, false, arcPaint);
    canvas.drawArc(
      outer,
      0,
      math.pi,
      false,
      arcPaint..color = Colors.white.withValues(alpha: 0.35),
    );
    canvas.drawCircle(
      center,
      radius * 0.08,
      Paint()..shader = shader,
    );
  }

  @override
  bool shouldRepaint(covariant _SonarPainter oldDelegate) => false;
}
