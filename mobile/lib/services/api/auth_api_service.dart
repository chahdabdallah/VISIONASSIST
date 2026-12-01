import 'package:dio/dio.dart'; // Provides HTTP requests and Dio error types.
import 'package:flutter_riverpod/flutter_riverpod.dart'; // Allows Riverpod to provide this service.

import '../api_client.dart'; // Imports the shared Sprint 1 Dio client.

class BackendAuthException implements Exception {
  // Represents a safe backend-login error.
  final String message; // Stores the message shown to the user.

  const BackendAuthException(this.message); // Creates an error with a message.

  @override // Overrides Dart's default string conversion.
  String toString() => message; // Returns the readable error message.
} // Ends BackendAuthException.

class BackendLoginResult {
  // Represents a successful backend login.
  final String accessToken; // Stores the FastAPI authentication token.
  final DateTime expiresAt; // Stores the estimated token expiry in UTC.

  const BackendLoginResult({
    // Creates a validated login result.
    required this.accessToken, // Requires the authentication token.
    required this.expiresAt, // Requires the expiration timestamp.
  }); // Ends the constructor.
} // Ends BackendLoginResult.

class AuthApiService {
  // Communicates with Member 3's existing login endpoint.
  final ApiClient _client; // Stores the centralized HTTP client.

  const AuthApiService(
    this._client,
  ); // Receives the shared client as a dependency.

  Future<BackendLoginResult> login({
    // Signs in and returns temporary authentication details.
    required String email, // Receives the user's email address.
    required String password, // Receives the user's password.
  }) async {
    // Starts the asynchronous login operation.
    final normalizedEmail = email
        .trim()
        .toLowerCase(); // Normalizes the email as the backend does.

    if (normalizedEmail.isEmpty || password.isEmpty) {
      // Rejects empty login credentials.
      throw const BackendAuthException(
        'Enter your email and password.',
      ); // Displays a validation error.
    } // Ends input validation.

    try {
      // Attempts to authenticate against FastAPI.
      final response = await _client.dio.post<dynamic>(
        // Sends an HTTP POST through the existing client.
        '/api/v1/auth/login', // Uses Member 3's implemented login endpoint.
        data: {
          // Creates the JSON request body.
          'email': normalizedEmail, // Sends the normalized email.
          'password': password, // Sends the password only in the request.
        }, // Ends the request body.
      ); // Waits for the login response.

      if (response.statusCode != 200) {
        // Checks the expected successful HTTP response.
        throw const BackendAuthException(
          'Login was not confirmed.',
        ); // Rejects an unexpected response.
      } // Ends HTTP status validation.

      final data = response.data; // Reads the backend JSON response.

      if (data is! Map<String, dynamic>) {
        // Ensures the response is a JSON object.
        throw const BackendAuthException(
          'Invalid login response.',
        ); // Rejects malformed response data.
      } // Ends JSON validation.

      final token = data['access_token']; // Reads the backend Bearer token.
      final tokenType = data['token_type']; // Reads the authentication scheme.
      final expiresIn =
          data['expires_in']; // Reads the token lifetime in seconds.

      if (token is! String || token.trim().isEmpty) {
        // Rejects a missing or empty access token.
        throw const BackendAuthException(
          'Backend access token is missing.',
        ); // Explains the authentication failure.
      } // Ends token validation.

      if (tokenType != 'bearer') {
        // Verifies the authentication type returned by FastAPI.
        throw const BackendAuthException(
          'Unsupported authentication type.',
        ); // Rejects an incompatible scheme.
      } // Ends token-type validation.

      if (expiresIn is! int || expiresIn <= 0) {
        // Requires a valid positive expiry duration.
        throw const BackendAuthException(
          'Invalid login expiration.',
        ); // Rejects invalid expiry data.
      } // Ends expiry validation.

      return BackendLoginResult(
        // Returns the validated backend login information.
        accessToken: token.trim(), // Stores the backend access token in memory.
        expiresAt: DateTime.now().toUtc().add(
          // Calculates an estimated UTC expiration time.
          Duration(
            seconds: expiresIn,
          ), // Uses the lifetime supplied by FastAPI.
        ), // Ends the expiration calculation.
      ); // Ends the login result.
    } on DioException catch (error) {
      // Handles network or HTTP errors raised by Dio.
      final statusCode = error
          .response
          ?.statusCode; // Gets the HTTP error code when available.

      if (statusCode == 401 || statusCode == 403) {
        // Detects invalid login credentials.
        throw const BackendAuthException(
          'Incorrect email or password.',
        ); // Displays a safe authentication message.
      } // Ends authentication error handling.

      if (statusCode == 503) {
        // Detects an unavailable backend service.
        throw const BackendAuthException(
          'The backend is unavailable.',
        ); // Explains the service problem.
      } // Ends server-availability handling.

      if (error.type ==
              DioExceptionType
                  .connectionError || // Checks for connectivity problems.
          error.type ==
              DioExceptionType
                  .connectionTimeout || // Checks for connection timeouts.
          error.type ==
              DioExceptionType.sendTimeout || // Checks for request timeouts.
          error.type == DioExceptionType.receiveTimeout) {
        // Checks for response timeouts.
        throw const BackendAuthException(
          'Cannot connect to FastAPI.',
        ); // Provides a network-related error.
      } // Ends connectivity error handling.

      throw const BackendAuthException(
        'Login request failed.',
      ); // Provides a safe fallback message.
    } // Ends network exception handling.
  } // Ends login.

  /// Creates an account on the backend and returns its sign-in token.
  /// Same rules as the backend: a valid email and at least 12 characters.
  Future<BackendLoginResult> register({
    required String email,
    required String password,
  }) async {
    final normalizedEmail = email.trim().toLowerCase();
    final at = normalizedEmail.indexOf('@');
    if (at <= 0 ||
        !normalizedEmail.substring(at + 1).contains('.') ||
        normalizedEmail.contains(' ')) {
      throw const BackendAuthException('Enter a valid email address.');
    }
    if (password.length < 12) {
      throw const BackendAuthException(
        'Use a password with at least 12 characters.',
      );
    }

    try {
      final response = await _client.dio.post<dynamic>(
        '/api/v1/auth/register',
        data: {'email': normalizedEmail, 'password': password},
      );
      if (response.statusCode != 201) {
        throw const BackendAuthException('The account could not be created.');
      }
      final data = response.data;
      if (data is! Map<String, dynamic>) {
        throw const BackendAuthException('The account could not be created.');
      }
      final token = data['access_token'];
      final tokenType = data['token_type'];
      final expiresIn = data['expires_in'];
      if (token is! String ||
          token.trim().isEmpty ||
          tokenType != 'bearer' ||
          expiresIn is! int ||
          expiresIn <= 0) {
        throw const BackendAuthException('The account could not be created.');
      }
      return BackendLoginResult(
        accessToken: token.trim(),
        expiresAt: DateTime.now().toUtc().add(Duration(seconds: expiresIn)),
      );
    } on DioException catch (error) {
      final statusCode = error.response?.statusCode;
      if (statusCode == 409) {
        throw const BackendAuthException(
          'An account with this email already exists. Sign in instead.',
        );
      }
      if (statusCode == 422) {
        throw const BackendAuthException('The account could not be created.');
      }
      if (statusCode == 503) {
        throw const BackendAuthException('The backend is unavailable.');
      }
      if (error.type == DioExceptionType.connectionError ||
          error.type == DioExceptionType.connectionTimeout ||
          error.type == DioExceptionType.sendTimeout ||
          error.type == DioExceptionType.receiveTimeout) {
        throw const BackendAuthException('Cannot connect to FastAPI.');
      }
      throw const BackendAuthException('The account could not be created.');
    }
  } // Ends register.
} // Ends AuthApiService.

final authApiServiceProvider = Provider<AuthApiService>((ref) {
  // Registers the login service with Riverpod.
  final client = ref.watch(
    apiClientProvider,
  ); // Retrieves the existing shared HTTP client.
  return AuthApiService(
    client,
  ); // Makes the login service available to the app.
}); // Ends the provider.
