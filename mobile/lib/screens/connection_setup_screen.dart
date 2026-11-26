import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../app/app_localizations.dart';
import '../app/app_theme.dart';
import '../config/runtime_connection_config.dart';
import '../state/runtime_connection_config_controller.dart';
import '../widgets/signal_widgets.dart';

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
  bool _showManual = false;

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
    _backendController.text = config.backendBaseUrl;
    _livekitController.text = config.livekitUrl;
    // A scanned code was already validated, so it is saved straight away.
    await _save();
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
          SnackBar(
            content: Text(AppLocalizations.of(context).get('connectionSaved')),
          ),
        );
        Navigator.of(context).pop();
      }
    } on FormatException catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(error.message)));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Widget _step(int number, String text) {
    return Row(
      children: [
        Container(
          width: 36,
          height: 36,
          alignment: Alignment.center,
          decoration: const BoxDecoration(
            color: Color(0xFF2B2147),
            shape: BoxShape.circle,
          ),
          child: Text(
            '$number',
            style: const TextStyle(
              fontSize: 17,
              fontWeight: FontWeight.w700,
              color: Color(0xFFDCC4FF),
            ),
          ),
        ),
        const SizedBox(width: 14),
        Expanded(
          child: Text(
            text,
            style: const TextStyle(
              fontSize: 17,
              height: 1.4,
              color: AppColors.text,
            ),
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final strings = AppLocalizations.of(context);
    final paired = ref.watch(runtimeConnectionConfigProvider).isComplete;
    return Scaffold(
      appBar: AppBar(title: Text(strings.get('pairTitle'))),
      body: SafeArea(
        child: SignalFillScroll(
          children: [
            Center(
              child: Container(
                width: 120,
                height: 120,
                margin: const EdgeInsets.only(top: 10),
                decoration: BoxDecoration(
                  color: const Color(0xFF1A1530),
                  borderRadius: BorderRadius.circular(32),
                  border: Border.all(
                    color: const Color(0xFF3E2F66),
                    width: 1.5,
                  ),
                ),
                child: const Icon(
                  Icons.qr_code_2_rounded,
                  size: 64,
                  color: AppColors.violet,
                ),
              ),
            ),
            Text(
              strings.get('connectToLaptop'),
              textAlign: TextAlign.center,
              style: const TextStyle(
                fontSize: 26,
                fontWeight: FontWeight.w700,
                color: AppColors.text,
              ),
            ),
            SignalCard(
              child: Column(
                spacing: 16,
                children: [
                  _step(1, strings.get('pairStep1')),
                  _step(2, strings.get('pairStep2')),
                  _step(3, strings.get('pairStep3')),
                ],
              ),
            ),
            if (paired)
              Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  const Icon(Icons.check_rounded, color: AppColors.cyan),
                  const SizedBox(width: 10),
                  Text(
                    strings.get('currentlyPaired'),
                    style: const TextStyle(
                      fontSize: 15,
                      color: Color(0xFF9FE4F5),
                    ),
                  ),
                ],
              ),
            if (_showManual) ...[
              SignalField(
                label: strings.get('serverAddress'),
                controller: _backendController,
                icon: Icons.dns_outlined,
                hint: 'http://192.168.x.x:8000',
                keyboardType: TextInputType.url,
              ),
              SignalField(
                label: strings.get('videoAddress'),
                controller: _livekitController,
                icon: Icons.videocam_outlined,
                hint: 'ws://192.168.x.x:7880',
                keyboardType: TextInputType.url,
              ),
              SignalSecondaryButton(
                label: _saving
                    ? strings.get('saving')
                    : strings.get('saveConnection'),
                onPressed: _saving ? null : _save,
              ),
            ],
            const Spacer(),
            SignalPrimaryButton(
              label: strings.get('scanPairingCode'),
              icon: Icons.qr_code_scanner_rounded,
              onPressed: _saving ? null : _scanPairingCode,
            ),
            if (!_showManual)
              SignalTextButton(
                label: strings.get('manualEntry'),
                onPressed: () => setState(() => _showManual = true),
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
    final strings = AppLocalizations.of(context);
    const corner = BorderSide(color: AppColors.cyan, width: 5);
    Widget bracket(Alignment alignment, Border border, BorderRadius radius) =>
        Align(
          alignment: alignment,
          child: Container(
            width: 52,
            height: 52,
            decoration: BoxDecoration(border: border, borderRadius: radius),
          ),
        );
    const r = Radius.circular(28);
    return Scaffold(
      backgroundColor: Colors.black,
      body: Stack(
        fit: StackFit.expand,
        children: [
          MobileScanner(onDetect: _onDetect),
          SafeArea(
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
                  child: Row(
                    children: [
                      IconButton.filledTonal(
                        tooltip: strings.get('closeLabel'),
                        style: IconButton.styleFrom(
                          backgroundColor: AppColors.ink.withValues(
                            alpha: 0.7,
                          ),
                          minimumSize: const Size(48, 48),
                        ),
                        onPressed: () => Navigator.of(context).pop(),
                        icon: const Icon(Icons.close_rounded, size: 26),
                      ),
                      Expanded(
                        child: Text(
                          strings.get('scanPairingTitle'),
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            fontSize: 22,
                            fontWeight: FontWeight.w700,
                            color: AppColors.text,
                          ),
                        ),
                      ),
                      const SizedBox(width: 48),
                    ],
                  ),
                ),
                const Spacer(),
                ExcludeSemantics(
                  child: SizedBox(
                    width: 260,
                    height: 260,
                    child: Stack(
                      children: [
                        bracket(
                          Alignment.topLeft,
                          const Border(left: corner, top: corner),
                          const BorderRadius.only(topLeft: r),
                        ),
                        bracket(
                          Alignment.topRight,
                          const Border(right: corner, top: corner),
                          const BorderRadius.only(topRight: r),
                        ),
                        bracket(
                          Alignment.bottomLeft,
                          const Border(left: corner, bottom: corner),
                          const BorderRadius.only(bottomLeft: r),
                        ),
                        bracket(
                          Alignment.bottomRight,
                          const Border(right: corner, bottom: corner),
                          const BorderRadius.only(bottomRight: r),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 40),
                Container(
                  margin: const EdgeInsets.symmetric(horizontal: 24),
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: AppColors.ink.withValues(alpha: 0.72),
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Column(
                    children: [
                      Text(
                        strings.get('scanInstruction'),
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 18,
                          height: 1.45,
                          color: AppColors.text,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        _error ?? strings.get('scanHint'),
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          fontSize: 15,
                          color: _error == null
                              ? const Color(0xFFB4BCC8)
                              : const Color(0xFFFF9B9B),
                        ),
                      ),
                    ],
                  ),
                ),
                const Spacer(),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
