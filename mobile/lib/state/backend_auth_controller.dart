import 'package:flutter_riverpod/flutter_riverpod.dart'; // Provides Riverpod state management.

import '../services/api/auth_api_service.dart'; // Imports the FastAPI login service.

enum BackendAuthStatus {
  // Defines the possible mobile authentication states.
  signedOut, // The user has not signed in.
  signingIn, // A login request is in progress.
  signedIn, // A valid backend login response was received.
  error, // Login failed.
} // Ends the authentication states.

class BackendAuthState {
  // Stores safe authentication information for the UI.
  final BackendAuthStatus status; // Stores the current login state.
  final DateTime? expiresAt; // Stores the estimated UTC token expiration.
  final String? errorMessage; // Stores an error message when login fails.

  const BackendAuthState({
    // Creates an immutable authentication state.
    required this.status, // Requires the current authentication status.
    this.expiresAt, // Allows expiry to be absent when signed out.
    this.errorMessage, // Allows errors to be absent.
  }); // Ends the constructor.
} // Ends BackendAuthState.

class BackendAuthController extends Notifier<BackendAuthState> {
  // Controls authentication using Riverpod.
  String? _accessToken; // Keeps the secret backend token private and in memory.
  int _requestNumber = 0; // Identifies the latest login attempt.
  bool _disposed =
      false; // Tracks whether Riverpod has disposed this controller.

  @override // Implements the Riverpod controller initialization method.
  BackendAuthState build() {
    // Creates the initial authentication state.
    _disposed = false; // Marks this controller as active.

    ref.onDispose(() {
      // Registers cleanup when the provider is destroyed.
      _disposed = true; // Prevents late login responses from updating state.
      _requestNumber++; // Invalidates any unfinished login request.
      _accessToken = null; // Releases the stored access token.
    }); // Ends the disposal callback.

    return const BackendAuthState(
      // Returns the initial logged-out state.
      status:
          BackendAuthStatus.signedOut, // Starts without an authenticated user.
    ); // Ends the initial state.
  } // Ends build.

  String? get validAccessToken {
    // Gives authorized application services a valid backend token.
    if (state.status != BackendAuthStatus.signedIn) {
      // Rejects access when not signed in.
      return null; // Indicates that authentication is unavailable.
    } // Ends the login-status check.

    final expiry = state.expiresAt; // Reads the estimated expiration timestamp.

    if (expiry == null || // Rejects a missing expiration timestamp.
        !expiry.isAfter(
          DateTime.now().toUtc().add(const Duration(seconds: 30)),
        )) {
      // Rejects expired or nearly expired credentials.
      return null; // Requires the user to sign in again.
    } // Ends the expiry check.

    return _accessToken; // Returns the private token only while it is valid.
  } // Ends validAccessToken.

  Future<void> signIn({
    // Performs a backend login through the API service.
    required String email, // Receives the email entered by the user.
    required String password, // Receives the password entered by the user.
  }) async {
    // Begins the asynchronous sign-in operation.
    if (state.status == BackendAuthStatus.signingIn) {
      // Checks for an existing login request.
      return; // Prevents duplicate simultaneous login requests.
    } // Ends duplicate-request prevention.

    final requestNumber =
        ++_requestNumber; // Gives this login attempt a unique number.
    _accessToken = null; // Clears any previously stored token.

    state = const BackendAuthState(
      // Updates the UI while authentication is in progress.
      status: BackendAuthStatus.signingIn, // Shows the signing-in state.
    ); // Ends the pending state.

    try {
      // Attempts to authenticate through the backend service.
      final result = await ref
          .read(authApiServiceProvider)
          .login(
            // Uses the existing FastAPI login endpoint.
            email: email, // Passes the email to the service.
            password: password, // Passes the password to the service.
          ); // Waits for the login response.

      if (_disposed || requestNumber != _requestNumber) {
        // Rejects a canceled or outdated login result.
        return; // Prevents restoring authentication after logout or disposal.
      } // Ends stale-response protection.

      _accessToken =
          result.accessToken; // Stores the backend token privately in memory.

      state = BackendAuthState(
        // Publishes a successful authentication state.
        status: BackendAuthStatus.signedIn, // Marks the user as signed in.
        expiresAt: result.expiresAt, // Records the token expiration time.
      ); // Ends the successful state.
    } on BackendAuthException catch (error) {
      // Handles expected login failures.
      if (_disposed || requestNumber != _requestNumber) {
        // Checks whether this login request was canceled or replaced.
        return; // Ignores an outdated login error.
      } // Ends the canceled-request check.

      state = BackendAuthState(
        // Publishes a safe authentication error.
        status: BackendAuthStatus.error, // Indicates that login failed.
        errorMessage:
            error.message, // Displays the error without exposing credentials.
      ); // Ends the error state.
    } catch (_) {
      // Handles unexpected failures without exposing implementation details.
      if (_disposed || requestNumber != _requestNumber) {
        // Checks whether this login attempt is no longer valid.
        return; // Prevents an old request from changing the authentication state.
      } // Ends the canceled-request check.

      state = const BackendAuthState(
        // Publishes a fallback failure state.
        status:
            BackendAuthStatus.error, // Indicates that login did not succeed.
        errorMessage: 'Unable to sign in.', // Displays a safe generic message.
      ); // Ends the fallback state.
    } // Ends login error handling.
  } // Ends signIn.

  /// Creates an account, then leaves the user signed in exactly as signIn does.
  Future<void> register({
    required String email,
    required String password,
  }) async {
    if (state.status == BackendAuthStatus.signingIn) {
      return; // Prevents duplicate simultaneous requests.
    }
    final requestNumber = ++_requestNumber;
    _accessToken = null;
    state = const BackendAuthState(status: BackendAuthStatus.signingIn);
    try {
      final result = await ref
          .read(authApiServiceProvider)
          .register(email: email, password: password);
      if (_disposed || requestNumber != _requestNumber) {
        return;
      }
      _accessToken = result.accessToken;
      state = BackendAuthState(
        status: BackendAuthStatus.signedIn,
        expiresAt: result.expiresAt,
      );
    } on BackendAuthException catch (error) {
      if (_disposed || requestNumber != _requestNumber) {
        return;
      }
      state = BackendAuthState(
        status: BackendAuthStatus.error,
        errorMessage: error.message,
      );
    } catch (_) {
      if (_disposed || requestNumber != _requestNumber) {
        return;
      }
      state = const BackendAuthState(
        status: BackendAuthStatus.error,
        errorMessage: 'The account could not be created.',
      );
    }
  } // Ends register.

  void signOut() {
    // Clears local authentication information.
    _requestNumber++; // Cancels any outstanding login result.
    _accessToken = null; // Removes the private backend access token.

    state = const BackendAuthState(
      // Resets the UI to its logged-out state.
      status: BackendAuthStatus.signedOut, // Indicates the user is signed out.
    ); // Ends the reset state.
  } // Ends signOut.
} // Ends BackendAuthController.

final backendAuthControllerProvider = // Declares the shared authentication controller provider.
NotifierProvider<BackendAuthController, BackendAuthState>(
  // Defines the Riverpod controller and state types.
  BackendAuthController
      .new, // Creates the authentication controller when needed.
); // Ends the provider declaration.
