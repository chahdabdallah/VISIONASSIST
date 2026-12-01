import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../config/app_config.dart';
import '../state/runtime_connection_config_controller.dart';

class ApiClient {
  final Dio dio;

  ApiClient([String? backendBaseUrl])
    : dio = Dio(
        BaseOptions(
          // The optional fallback keeps isolated service tests compatible;
          // production always supplies the saved runtime value through Riverpod.
          baseUrl: backendBaseUrl ?? AppConfig.backendBaseUrl,
          connectTimeout: const Duration(seconds: 10),
          receiveTimeout: const Duration(seconds: 10),
          headers: {'Content-Type': 'application/json'},
        ),
      );

  Future<Response<dynamic>> get(String path) async {
    try {
      return await dio.get(path);
    } on DioException catch (e) {
      throw Exception(_handleError(e));
    }
  }

  Future<Response<dynamic>> post(String path, {dynamic data}) async {
    try {
      return await dio.post(path, data: data);
    } on DioException catch (e) {
      throw Exception(_handleError(e));
    }
  }

  String _handleError(DioException error) {
    switch (error.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.receiveTimeout:
      case DioExceptionType.sendTimeout:
        return 'Connection timed out. Please try again.';

      case DioExceptionType.connectionError:
        return 'Unable to connect to the server.';

      case DioExceptionType.badResponse:
        return 'Server returned an error (${error.response?.statusCode}).';

      default:
        return 'An unexpected network error occurred.';
    }
  }
}

final apiClientProvider = Provider<ApiClient>((ref) {
  final config = ref.watch(runtimeConnectionConfigProvider);
  return ApiClient(config.backendBaseUrl);
});
