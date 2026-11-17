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

  QuestionApiException _error(DioException error, {required bool uploading}) {
    final code = error.response?.statusCode;
    final payload = error.response?.data;
    final errorPayload = payload is Map ? payload['error'] : null;
    final backendMessage = errorPayload is Map
        ? errorPayload['message'] as String?
        : payload is Map
        ? payload['detail'] as String?
        : null;
    final fallback = switch (code) {
      401 => 'Your sign-in expired. Please sign in again.',
      403 => 'You do not have access to this question.',
      404 =>
        uploading
            ? 'The camera session is no longer available.'
            : 'This question is no longer available.',
      409 =>
        uploading
            ? 'The camera session is not active or the request conflicts with an earlier submission.'
            : 'This question can no longer be processed.',
      413 =>
        'The recording is too large. Record a shorter question and try again.',
      415 => 'The recording format is not supported.',
      422 => 'The recording was rejected by the backend.',
      429 =>
        'Too many questions were submitted. Please wait before trying again.',
      503 =>
        'The question service is temporarily unavailable. Please try again.',
      _ =>
        uploading
            ? 'Unable to upload the recording. Please try again.'
            : 'Unable to check question processing.',
    };
    return QuestionApiException(
      backendMessage?.trim().isNotEmpty == true ? backendMessage! : fallback,
      statusCode: code,
    );
  }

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
      throw _error(error, uploading: true);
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
      throw _error(error, uploading: false);
    }
  }
}

final questionApiServiceProvider = Provider<QuestionApiService>(
  (ref) => QuestionApiService(ref.watch(apiClientProvider)),
);
