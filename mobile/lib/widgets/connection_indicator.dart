import 'package:flutter/material.dart';

class ConnectionIndicator extends StatelessWidget {
  final bool isConnected;

  const ConnectionIndicator({super.key, required this.isConnected});

  @override
  Widget build(BuildContext context) {
    final status = isConnected ? 'Connected' : 'Not connected';

    return Semantics(
      label: 'Connection status: $status',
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
