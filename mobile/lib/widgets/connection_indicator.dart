import 'package:flutter/material.dart';

import '../app/app_theme.dart';
import '../app/app_localizations.dart';

class ConnectionIndicator extends StatelessWidget {
  final bool isConnected;
  final String? statusOverride;

  const ConnectionIndicator({
    super.key,
    required this.isConnected,
    this.statusOverride,
  });

  @override
  Widget build(BuildContext context) {
    final strings = AppLocalizations.of(context);
    final status =
        statusOverride ??
        (isConnected ? strings.get('connected') : strings.get('notConnected'));

    return Semantics(
      label: '${strings.get('connection')}: $status',
      liveRegion: true,
      excludeSemantics: true,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 12,
            height: 12,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: isConnected ? AppColors.cyan : AppColors.muted,
              boxShadow: isConnected
                  ? [
                      BoxShadow(
                        color: AppColors.cyan.withValues(alpha: 0.35),
                        blurRadius: 8,
                        spreadRadius: 2,
                      ),
                    ]
                  : null,
            ),
          ),
          const SizedBox(width: 10),
          Text(
            status,
            style: const TextStyle(fontSize: 18, color: AppColors.soft),
          ),
        ],
      ),
    );
  }
}
