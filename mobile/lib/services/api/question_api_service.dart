import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../models/question_answer.dart';
import '../api_client.dart';

class QuestionApiException implements Exception {
  final String message;
  final int? statusCode;
  const QuestionApiException(this.message, {this.statusCode});
}

class QuestionApiService {
  final ApiClient _client;
  const QuestionApiService(this._client);
  Options _auth(String token) =>
      Options(headers: {'Authorization': 'Bearer $token'});
  Future<QuestionAccepted> upload({
    required String token,
    required String sessionId,
    required String language,
    required String clientRequestId,
    required File audio,
  }) async {
    try {
      final response = await _client.dio.post<dynamic>(
        '/api/v1/questions/audio',
        data: FormData.fromMap({
          'session_id': sessionId,
          'language': language,
          'client_request_id': clientRequestId,
          'audio': await MultipartFile.fromFile(
            audio.path,
            filename: 'question.wav',
            contentType: DioMediaType('audio', 'wav'),
          ),
        }),
        options: _auth(token),
      );
      if (response.statusCode != 202 || response.data is! Map) {
        throw const QuestionApiException(
          'The backend did not accept the recording.',
        );
      }
      return QuestionAccepted.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (error) {
      final code = error.response?.statusCode;
      throw QuestionApiException(
        code == 401
            ? 'Your sign-in expired. Please sign in again.'
            : code == 422
            ? 'The recording was rejected by the backend.'
            : 'Unable to upload the recording. Please try again.',
        statusCode: code,
      );
    }
  }

  Future<QuestionResult> status({
    required String token,
    required String questionId,
  }) async {
    try {
      final response = await _client.dio.get<dynamic>(
        '/api/v1/questions/$questionId',
        options: _auth(token),
      );
      if (response.data is! Map) {
        throw const QuestionApiException('Invalid question status response.');
      }
      return QuestionResult.fromJson(
        Map<String, dynamic>.from(response.data as Map),
      );
    } on DioException catch (error) {
      final code = error.response?.statusCode;
      throw QuestionApiException(
        code == 401
            ? 'Your sign-in expired. Sign in again to continue checking this question.'
            : 'Unable to check question processing.',
        statusCode: code,
      );
    }
  }
}

final questionApiServiceProvider = Provider<QuestionApiService>(
  (ref) => QuestionApiService(ref.watch(apiClientProvider)),
);
