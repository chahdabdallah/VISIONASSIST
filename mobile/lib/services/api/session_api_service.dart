import 'package:dio/dio.dart'; // Provides HTTP requests and network error handling.
import 'package:flutter_riverpod/flutter_riverpod.dart'; // Makes the API service available through Riverpod.

import '../../models/streaming_session.dart'; // Imports our validated backend session model.
import '../api_client.dart'; // Reuses the centralized Dio client from Sprint 1.

class SessionApiException implements Exception {
  // Represents a safe session API error.
  final String message; // Stores the explanation shown to the user.

  const SessionApiException(
    this.message,
  ); // Creates an exception with a readable message.

  @override // Indicates that we are overriding an existing Dart method.
  String toString() => message; // Returns the readable error without exposing secrets.
} // Ends SessionApiException.

class SessionApiService {
  // Handles communication with FastAPI's session endpoints.
  final ApiClient _client; // Stores the shared Dio API client.

  const SessionApiService(
    this._client,
  ); // Receives the API client through dependency injection.

  static final RegExp _uuidPattern = RegExp(
    // Defines the expected UUID format.
    r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$', // Matches a standard UUID.
  ); // Completes the UUID pattern.

  Options _authorizedOptions(String accessToken) {
    // Builds authorization options for protected API requests.
    final token = accessToken
        .trim(); // Removes accidental spaces from the backend login token.

    if (token.isEmpty) {
      // Checks whether the user has an access token.
      throw const SessionApiException(
        'Please sign in before starting a session.',
      ); // Prevents an unauthenticated request.
    } // Ends the authentication check.

    return Options(
      // Creates request-specific HTTP options.
      headers: {
        'Authorization': 'Bearer $token',
      }, // Sends Member 3's required Bearer authentication header.
    ); // Returns the authenticated request options.
  } // Ends the authorization helper.

  String _validatedSessionId(String sessionId) {
    // Validates an ID before using it in an endpoint URL.
    final id = sessionId.trim(); // Removes surrounding whitespace.

    if (!_uuidPattern.hasMatch(id)) {
      // Rejects IDs that do not have the expected UUID structure.
      throw const SessionApiException(
        'Invalid session ID.',
      ); // Reports the invalid ID safely.
    } // Ends UUID validation.

    return id; // Returns the validated session identifier.
  } // Ends the session ID helper.

  Map<String, dynamic> _jsonObject(dynamic value) {
    // Converts a server response into a JSON object.
    if (value is! Map) {
      // Rejects responses that are not JSON objects.
      throw const SessionApiException(
        'Invalid response from the backend.',
      ); // Reports the invalid response.
    } // Ends the response-type check.

    try {
      // Attempts to convert the JSON object into a typed Dart map.
      return Map<String, dynamic>.from(
        value,
      ); // Copies response fields using string keys.
    } catch (_) {
      // Handles incorrectly typed JSON keys.
      throw const SessionApiException(
        'Invalid response format from the backend.',
      ); // Reports malformed JSON safely.
    } // Ends JSON conversion.
  } // Ends the JSON helper.

  SessionApiException _networkError(DioException error) {
    // Converts Dio errors into safe user-facing messages.
    final code = error
        .response
        ?.statusCode; // Reads the HTTP status code when available.

    if (code == 401 || code == 403) {
      // Checks for failed or missing authentication.
      return const SessionApiException(
        'Your sign-in is invalid or expired. Please sign in again.',
      ); // Explains the authentication problem.
    } // Ends authentication error handling.

    if (code == 404) {
      // Checks whether the requested session was not found.
      return const SessionApiException(
        'The requested session was not found.',
      ); // Displays a missing-session error.
    } // Ends not-found handling.

    if (code == 409) {
      // Checks for conflicting session operations.
      return const SessionApiException(
        'The server rejected this session operation.',
      ); // Reports the conflict.
    } // Ends conflict handling.

    if (code == 503) {
      // Checks whether a required backend service is unavailable.
      return const SessionApiException(
        'The session service is unavailable. Please try again.',
      ); // Reports backend unavailability.
    } // Ends service-unavailable handling.

    if (error.type ==
            DioExceptionType
                .connectionTimeout || // Detects connection timeouts.
        error.type ==
            DioExceptionType.sendTimeout || // Detects request-sending timeouts.
        error.type ==
            DioExceptionType
                .receiveTimeout || // Detects response-receiving timeouts.
        error.type == DioExceptionType.connectionError) {
      // Detects network connection failures.
      return const SessionApiException(
        'Cannot reach the backend. Check your connection.',
      ); // Provides a network error message.
    } // Ends connectivity error handling.

    return SessionApiException(
      // Creates a fallback error for unexpected HTTP failures.
      code == null
          ? 'The session request failed.'
          : 'The session request failed (HTTP $code).', // Shows only safe diagnostic information.
    ); // Returns the fallback exception.
  } // Ends network error handling.

  Future<StreamingSession> createSession({
    // Creates a session and returns validated publisher credentials.
    required String accessToken, // Requires the user's FastAPI login token.
    String language = 'en', // Uses English unless the caller selects French.
  }) async {
    // Begins the asynchronous session-creation operation.
    if (language != 'en' && language != 'fr') {
      // Accepts only languages supported by the backend.
      throw const SessionApiException(
        'Unsupported session language.',
      ); // Rejects an invalid language.
    } // Ends language validation.

    final options = _authorizedOptions(
      accessToken,
    ); // Prepares the protected HTTP request.

    try {
      // Attempts to create a real session through FastAPI.
      final response = await _client.dio.post<dynamic>(
        // Sends the request through the shared Dio client.
        '/api/v1/sessions', // Uses Member 3's implemented session-creation endpoint.
        data: {'language': language}, // Sends the required JSON request body.
        options: options, // Includes the authorized user's Bearer token.
      ); // Waits for FastAPI's response.

      if (response.statusCode != 201) {
        // Checks the backend's documented success status.
        throw const SessionApiException(
          'The backend did not confirm session creation.',
        ); // Rejects unexpected responses.
      } // Ends HTTP success validation.

      final json = _jsonObject(
        response.data,
      ); // Reads the JSON response safely.

      return StreamingSession.fromJson(
        json,
      ); // Validates the room, identity, publisher token, and expiry.
    } on DioException catch (error) {
      // Handles connection failures and HTTP errors.
      throw _networkError(
        error,
      ); // Converts the Dio error into a safe application error.
    } on FormatException {
      // Handles invalid credentials or other session fields.
      throw const SessionApiException(
        'The backend returned invalid streaming credentials.',
      ); // Prevents use of invalid credentials.
    } // Ends session-creation error handling.
  } // Ends createSession.

  Future<String> stopSession({
    // Requests backend termination of an existing session.
    required String sessionId, // Identifies the session that must be stopped.
    required String
    accessToken, // Supplies the user's backend authentication token.
  }) async {
    // Begins the asynchronous stop operation.
    final id = _validatedSessionId(
      sessionId,
    ); // Validates the provided session UUID.
    final options = _authorizedOptions(
      accessToken,
    ); // Prepares the authenticated request.

    try {
      // Attempts to notify FastAPI that the session must stop.
      final response = await _client.dio.post<dynamic>(
        // Sends an authenticated HTTP POST request.
        '/api/v1/sessions/$id/stop', // Uses Member 3's actual stop endpoint.
        options: options, // Includes the required Bearer token.
      ); // Waits for the stop response.

      final json = _jsonObject(
        response.data,
      ); // Reads the backend's stop response.
      final status = json['status']; // Reads the canonical backend stop state.

      if (json['session_id'] !=
              id || // Checks that FastAPI responded for the requested session.
          (status != 'stopping' && status != 'stopped')) {
        // Accepts the two supported stop responses.
        throw const SessionApiException(
          'Invalid session termination response.',
        ); // Rejects an unexpected response.
      } // Ends response validation.

      return status as String; // Returns the confirmed backend stop state.
    } on DioException catch (error) {
      // Handles failed termination requests.
      throw _networkError(error); // Reports an appropriate safe error.
    } // Ends stop error handling.
  } // Ends stopSession.

  Future<StreamingSession> refreshCameraCredentials({
    required String sessionId,
    required String accessToken,
  }) async {
    final id = _validatedSessionId(sessionId);
    try {
      final response = await _client.dio.post<dynamic>(
        '/api/v1/sessions/$id/camera-token',
        options: _authorizedOptions(accessToken),
      );
      final json = _jsonObject(response.data);
      if (json['session_id'] != id || json['livekit'] is! Map) {
        throw const SessionApiException('Invalid camera credential response.');
      }
      return StreamingSession.fromJson({
        'session_id': id,
        'status': 'active',
        'livekit': json['livekit'],
      });
    } on DioException catch (error) {
      throw _networkError(error);
    } on FormatException {
      throw const SessionApiException(
        'The backend returned invalid camera credentials.',
      );
    }
  }

  Future<Map<String, dynamic>> getSessionStatus({
    // Retrieves the latest authoritative session status.
    required String sessionId, // Identifies the session being inspected.
    required String
    accessToken, // Supplies authentication for the protected endpoint.
  }) async {
    // Begins the asynchronous status request.
    final id = _validatedSessionId(sessionId); // Validates the session UUID.
    final options = _authorizedOptions(
      accessToken,
    ); // Creates authorized HTTP options.

    try {
      // Attempts to request the current backend status.
      final response = await _client.dio.get<dynamic>(
        // Sends an HTTP GET request through shared Dio.
        '/api/v1/sessions/$id/status', // Uses Member 3's implemented session-status endpoint.
        options: options, // Includes the Bearer authorization header.
      ); // Waits for the backend response.

      final json = _jsonObject(
        response.data,
      ); // Reads the status response as a JSON map.
      final status =
          json['status']; // Reads the canonical backend session state.

      const validStates = {
        // Defines the five backend lifecycle states.
        'created', // The backend created the session.
        'active', // The backend considers the session active.
        'stopping', // Termination is underway.
        'stopped', // Termination has completed.
        'failed', // The backend reports a failed session.
      }; // Ends the supported state collection.

      if (json['session_id'] != id || !validStates.contains(status)) {
        // Validates the response ID and lifecycle status.
        throw const SessionApiException(
          'Invalid session status response.',
        ); // Rejects inconsistent backend state.
      } // Ends status validation.

      return json; // Returns the actual backend status and component-health fields.
    } on DioException catch (error) {
      // Handles failed status requests.
      throw _networkError(
        error,
      ); // Converts the network failure into a safe error.
    } // Ends status error handling.
  } // Ends getSessionStatus.
} // Ends SessionApiService.

final sessionApiServiceProvider = Provider<SessionApiService>((ref) {
  // Registers the session service with Riverpod.
  final client = ref.watch(
    apiClientProvider,
  ); // Reuses the centralized backend HTTP client.
  return SessionApiService(
    client,
  ); // Provides the session API service to the mobile application.
}); // Ends the Riverpod provider declaration.
