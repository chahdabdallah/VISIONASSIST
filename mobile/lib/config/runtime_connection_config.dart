import 'package:shared_preferences/shared_preferences.dart';

import 'app_config.dart';

/// The two non-secret endpoints a phone needs on a trusted network.
class RuntimeConnectionConfig {
  final String backendBaseUrl;
  final String livekitUrl;

  const RuntimeConnectionConfig({
    required this.backendBaseUrl,
    required this.livekitUrl,
  });

  factory RuntimeConnectionConfig.fromBuildDefaults() {
    return RuntimeConnectionConfig(
      backendBaseUrl: AppConfig.backendBaseUrl,
      livekitUrl: AppConfig.livekitUrl,
    );
  }

  bool get isComplete => backendBaseUrl.isNotEmpty && livekitUrl.isNotEmpty;

  RuntimeConnectionConfig normalized() {
    return RuntimeConnectionConfig(
      backendBaseUrl: backendBaseUrl.trim().replaceFirst(RegExp(r'/+$'), ''),
      livekitUrl: livekitUrl.trim().replaceFirst(RegExp(r'/+$'), ''),
    );
  }

  void validate() {
    final backend = Uri.tryParse(backendBaseUrl);
    final livekit = Uri.tryParse(livekitUrl);
    if (backend == null ||
        !backend.hasAuthority ||
        !{'http', 'https'}.contains(backend.scheme)) {
      throw const FormatException(
        'Backend URL must start with http:// or https://.',
      );
    }
    if (livekit == null ||
        !livekit.hasAuthority ||
        !{'ws', 'wss'}.contains(livekit.scheme)) {
      throw const FormatException(
        'LiveKit URL must start with ws:// or wss://.',
      );
    }
  }
}

class RuntimeConnectionConfigStore {
  static const _backendKey = 'runtime_backend_base_url';
  static const _livekitKey = 'runtime_livekit_url';

  const RuntimeConnectionConfigStore();

  Future<RuntimeConnectionConfig> load() async {
    final preferences = await SharedPreferences.getInstance();
    final defaults = RuntimeConnectionConfig.fromBuildDefaults();
    return RuntimeConnectionConfig(
      backendBaseUrl:
          preferences.getString(_backendKey) ?? defaults.backendBaseUrl,
      livekitUrl: preferences.getString(_livekitKey) ?? defaults.livekitUrl,
    ).normalized();
  }

  Future<void> save(RuntimeConnectionConfig config) async {
    final normalized = config.normalized();
    normalized.validate();
    final preferences = await SharedPreferences.getInstance();
    await preferences.setString(_backendKey, normalized.backendBaseUrl);
    await preferences.setString(_livekitKey, normalized.livekitUrl);
  }
}
