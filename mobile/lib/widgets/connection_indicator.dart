import 'package:flutter/material.dart';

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
          Icon(
            Icons.circle,
            color: isConnected ? Colors.green.shade700 : Colors.red.shade700,
            size: 14,
          ),
          const SizedBox(width: 8),
          Text(status, style: const TextStyle(fontSize: 18)),
        ],
      ),
    );
  }
}
