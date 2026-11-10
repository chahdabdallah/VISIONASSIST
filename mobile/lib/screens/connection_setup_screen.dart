import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../config/runtime_connection_config.dart';
import '../state/runtime_connection_config_controller.dart';

class ConnectionSetupScreen extends ConsumerStatefulWidget {
  const ConnectionSetupScreen({super.key});

  @override
  ConsumerState<ConnectionSetupScreen> createState() =>
      _ConnectionSetupScreenState();
}

class _ConnectionSetupScreenState extends ConsumerState<ConnectionSetupScreen> {
  late final TextEditingController _backendController;
  late final TextEditingController _livekitController;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    final config = ref.read(runtimeConnectionConfigProvider);
    _backendController = TextEditingController(text: config.backendBaseUrl);
    _livekitController = TextEditingController(text: config.livekitUrl);
  }

  @override
  void dispose() {
    _backendController.dispose();
    _livekitController.dispose();
    super.dispose();
  }

  Future<void> _scanPairingCode() async {
    final config = await Navigator.of(context).push<RuntimeConnectionConfig>(
      MaterialPageRoute(builder: (_) => const _PairingScannerScreen()),
    );
    if (!mounted || config == null) return;
    setState(() {
      _backendController.text = config.backendBaseUrl;
      _livekitController.text = config.livekitUrl;
    });
  }

  Future<void> _save() async {
    final config = RuntimeConnectionConfig(
      backendBaseUrl: _backendController.text,
      livekitUrl: _livekitController.text,
    ).normalized();
    try {
      config.validate();
      setState(() => _saving = true);
      await ref.read(runtimeConnectionConfigProvider.notifier).save(config);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Connection saved. Sign in or start a new session.'),
          ),
        );
        Navigator.of(context).pop();
      }
    } on FormatException catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(error.message)));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Connect to VISIONASSIST')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            const Text(
              'Pair this phone',
              style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 12),
            const Text(
              'On the laptop dashboard, open Live Stream and scan the Pair phone QR code. '
              'This saves only server addresses—never your email, password, or access token.',
            ),
            const SizedBox(height: 20),
            FilledButton.icon(
              onPressed: _saving ? null : _scanPairingCode,
              icon: const Icon(Icons.qr_code_scanner),
              label: const Text('Scan pairing QR code'),
            ),
            const SizedBox(height: 24),
            const Divider(),
            const SizedBox(height: 16),
            TextField(
              controller: _backendController,
              keyboardType: TextInputType.url,
              autocorrect: false,
              enableSuggestions: false,
              decoration: const InputDecoration(
                labelText: 'FastAPI address',
                hintText: 'http://192.168.x.x:8000',
              ),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _livekitController,
              keyboardType: TextInputType.url,
              autocorrect: false,
              enableSuggestions: false,
              decoration: const InputDecoration(
                labelText: 'LiveKit address',
                hintText: 'ws://192.168.x.x:7880',
              ),
            ),
            const SizedBox(height: 12),
            const Text(
              'Manual entry is useful for a stable Tailscale hostname. Use the exact endpoints shown by the dashboard.',
              style: TextStyle(fontSize: 13),
            ),
            const SizedBox(height: 24),
            FilledButton(
              onPressed: _saving ? null : _save,
              child: Text(_saving ? 'Saving…' : 'Save connection'),
            ),
          ],
        ),
      ),
    );
  }
}

class _PairingScannerScreen extends StatefulWidget {
  const _PairingScannerScreen();

  @override
  State<_PairingScannerScreen> createState() => _PairingScannerScreenState();
}

class _PairingScannerScreenState extends State<_PairingScannerScreen> {
  bool _handled = false;
  String? _error;

  RuntimeConnectionConfig _parse(String value) {
    final uri = Uri.tryParse(value.trim());
    if (uri == null || uri.scheme != 'visionassist' || uri.host != 'pair') {
      throw const FormatException('This is not a VISIONASSIST pairing code.');
    }
    final config = RuntimeConnectionConfig(
      backendBaseUrl: uri.queryParameters['backend'] ?? '',
      livekitUrl: uri.queryParameters['livekit'] ?? '',
    ).normalized();
    config.validate();
    return config;
  }

  void _onDetect(BarcodeCapture capture) {
    if (_handled || capture.barcodes.isEmpty) return;
    final value = capture.barcodes.first.rawValue;
    if (value == null) return;
    try {
      final config = _parse(value);
      _handled = true;
      Navigator.of(context).pop(config);
    } on FormatException catch (error) {
      setState(() => _error = error.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Scan pairing QR code')),
      body: Stack(
        fit: StackFit.expand,
        children: [
          MobileScanner(onDetect: _onDetect),
          if (_error != null)
            Align(
              alignment: Alignment.bottomCenter,
              child: Container(
                color: Colors.black87,
                padding: const EdgeInsets.all(16),
                child: Text(
                  _error!,
                  style: const TextStyle(color: Colors.white),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
