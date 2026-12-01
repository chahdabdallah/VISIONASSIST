import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../config/runtime_connection_config.dart';

class RuntimeConnectionConfigController
    extends Notifier<RuntimeConnectionConfig> {
  RuntimeConnectionConfigController([this._initial]);

  final RuntimeConnectionConfig? _initial;
  final RuntimeConnectionConfigStore _store =
      const RuntimeConnectionConfigStore();

  @override
  RuntimeConnectionConfig build() {
    return _initial ?? RuntimeConnectionConfig.fromBuildDefaults();
  }

  Future<void> save(RuntimeConnectionConfig config) async {
    final normalized = config.normalized();
    await _store.save(normalized);
    state = normalized;
  }
}

final runtimeConnectionConfigProvider =
    NotifierProvider<
      RuntimeConnectionConfigController,
      RuntimeConnectionConfig
    >(RuntimeConnectionConfigController.new);
