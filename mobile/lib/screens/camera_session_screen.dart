import 'dart:async'; // Provides unawaited for asynchronous button and cleanup actions.

import 'package:flutter/material.dart'; // Provides Flutter screen widgets.
import 'package:flutter_riverpod/flutter_riverpod.dart'; // Connects widgets to Riverpod state.
import 'package:livekit_client/livekit_client.dart'; // Provides the live camera video renderer.

import '../state/backend_auth_controller.dart'; // Provides backend login state and actions.
import '../app/app_localizations.dart';
import '../app/app_theme.dart'; // Provides the VISIONASSIST colour palette.
import '../state/runtime_connection_config_controller.dart'; // Provides saved runtime network settings.
import '../state/session_lifecycle_controller.dart'; // Provides streaming session state and actions.
import 'voice_question_screen.dart'; // Provides the in-session voice interaction screen.

String _localizedSessionMessage(String message, AppLocalizations strings) =>
    switch (message) {
      'Camera permission is required to start streaming.' => strings.get(
        'cameraPermissionError',
      ),
      'The session service is unavailable. Please try again.' => strings.get(
        'sessionUnavailable',
      ),
      'Cannot connect to FastAPI.' => strings.get('cannotConnect'),
      'Unable to sign in.' => strings.get('signInFailed'),
      'Enter a valid email address.' => strings.get('invalidEmail'),
      'Use a password with at least 12 characters.' => strings.get(
        'passwordTooShort',
      ),
      'An account with this email already exists. Sign in instead.' =>
        strings.get('accountExists'),
      'The account could not be created.' => strings.get(
        'accountCreationFailed',
      ),
      'The passwords do not match.' => strings.get('passwordsDoNotMatch'),
      _ => message,
    };

class CameraSessionScreen extends ConsumerStatefulWidget {
  // Defines the camera session screen.
  const CameraSessionScreen({
    super.key,
  }); // Creates the screen with an optional Flutter key.

  @override // Overrides the StatefulWidget state factory.
  ConsumerState<CameraSessionScreen>
  createState() => // Creates the screen's mutable UI state.
      _CameraSessionScreenState(); // Returns the camera screen state.
} // Ends CameraSessionScreen.

class _CameraSessionScreenState
    extends
        ConsumerState<
          CameraSessionScreen
        > // Defines the screen's private state.
    with WidgetsBindingObserver {
  // Allows the screen to observe Android application lifecycle events.
  final TextEditingController _emailController =
      TextEditingController(); // Holds the email entered for backend login.
  final TextEditingController _passwordController =
      TextEditingController(); // Holds the password entered for backend login.
  final TextEditingController _confirmController =
      TextEditingController(); // Holds the repeated password when creating an account.
  bool _creatingAccount = false; // Shows the Create account form instead of Sign In.
  String? _localAuthError; // A form problem found before contacting the backend.

  late final BackendAuthController
  _authController; // Holds the Riverpod backend authentication controller.
  late final SessionLifecycleController
  _sessionController; // Holds the Riverpod streaming lifecycle controller.

  @override // Overrides the screen initialization method.
  void initState() {
    // Runs once when this screen is created.
    super.initState(); // Initializes the parent Flutter widget state.

    WidgetsBinding.instance.addObserver(
      this,
    ); // Registers Android lifecycle notifications.

    _authController = ref.read(
      backendAuthControllerProvider.notifier,
    ); // Retrieves backend login actions.
    _sessionController = ref.read(
      sessionLifecycleControllerProvider.notifier,
    ); // Retrieves streaming lifecycle actions.
  } // Ends initialization.

  @override // Overrides the Android lifecycle notification method.
  void didChangeAppLifecycleState(AppLifecycleState appState) {
    // Receives foreground and background changes.
    if (!mounted) {
      // Checks whether the screen is still active.
      return; // Ignores events after the screen is removed.
    } // Ends mounted check.

    if (appState !=
            AppLifecycleState
                .paused && // Checks whether Android has paused the application.
        appState != AppLifecycleState.hidden) {
      // Also checks whether the application is hidden.
      return; // Does not automatically restart camera publication on resume.
    } // Ends lifecycle filtering.

    final current = ref
        .read(sessionLifecycleControllerProvider)
        .status; // Reads the current Riverpod streaming state.

    if (current == SessionLifecycleStatus.creatingSession) {
      // Detects an unfinished backend session request.
      unawaited(
        _sessionController.stopSession(),
      ); // Cancels startup and requests session termination if created.
    } else if (current ==
            SessionLifecycleStatus
                .connecting || // Detects an in-progress LiveKit connection.
        current ==
            SessionLifecycleStatus
                .streaming || // Detects active camera publication.
        current == SessionLifecycleStatus.reconnecting) {
      // Detects a temporary network interruption.
      unawaited(
        _sessionController.stopCamera(),
      ); // Stops camera publication while preserving the session.
    } // Ends background camera protection.
  } // Ends application lifecycle handling.

  @override // Overrides Flutter's screen cleanup method.
  void dispose() {
    // Runs when the user leaves this screen.
    WidgetsBinding.instance.removeObserver(
      this,
    ); // Stops receiving application lifecycle events.

    unawaited(
      _sessionController.stopSession(),
    ); // Requests full camera and backend session termination.

    _emailController.dispose(); // Releases the email text controller.
    _passwordController.clear(); // Removes the password from the input field.
    _passwordController.dispose(); // Releases the password text controller.
    _confirmController.clear(); // Removes the repeated password.
    _confirmController.dispose(); // Releases the repeated-password controller.

    super.dispose(); // Completes Flutter widget cleanup.
  } // Ends screen disposal.

  Future<void> _signIn() async {
    // Performs backend login when the user taps Sign In.
    await _authController.signIn(
      // Calls the Riverpod authentication controller.
      email: _emailController.text, // Sends the entered email.
      password: _passwordController.text, // Sends the entered password.
    ); // Waits for the login operation to finish.

    if (mounted) {
      // Checks whether the screen still exists.
      _passwordController.clear(); // Removes the password from the text field.
    } // Ends mounted check.
  } // Ends login action.

  Future<void> _register() async {
    // Creates an account, then the user is signed in exactly as after Sign In.
    if (_passwordController.text != _confirmController.text) {
      setState(() => _localAuthError = 'The passwords do not match.');
      return;
    }
    setState(() => _localAuthError = null);
    await _authController.register(
      email: _emailController.text,
      password: _passwordController.text,
    );
    if (mounted) {
      _passwordController.clear();
      _confirmController.clear();
    }
  } // Ends account creation.

  void _toggleCreateAccount() {
    // Switches between the Sign In and Create account forms.
    setState(() {
      _creatingAccount = !_creatingAccount;
      _localAuthError = null;
      _confirmController.clear();
    });
  }

  Future<void> _signOut() async {
    // Ends the session before clearing authentication.
    await _sessionController
        .stopSession(); // Stops video and requests backend termination.

    if (!mounted) {
      // Checks whether the screen still exists.
      return; // Avoids accessing a removed widget.
    } // Ends mounted check.

    final session = ref.read(
      sessionLifecycleControllerProvider,
    ); // Reads the post-stop session state.

    if (session.sessionId != null) {
      // Checks whether backend termination remains unconfirmed.
      ScaffoldMessenger.of(context).showSnackBar(
        // Displays a warning to the user.
        const SnackBar(
          content: Text(
            'Session termination is not confirmed. Please retry Stop Session.',
          ),
        ), // Explains why logout is postponed.
      ); // Ends the notification.
      return; // Keeps authentication available for retrying backend Stop.
    } // Ends termination validation.

    _authController.signOut(); // Clears the in-memory backend access token.
  } // Ends logout action.

  double _previewAspectRatio(BuildContext context) =>
      MediaQuery.orientationOf(context) == Orientation.landscape
      ? 16 / 9
      : 9 / 16;

  /// In landscape the full-width 16:9 preview is taller than the screen, so
  /// its edges needed scrolling. Cap its height there and centre it; portrait
  /// keeps the full-width preview exactly as before.
  Widget _fitPreviewToScreen(BuildContext context, Widget preview) {
    if (MediaQuery.orientationOf(context) != Orientation.landscape) {
      return preview;
    }
    final size = MediaQuery.sizeOf(context);
    final padding = MediaQuery.paddingOf(context);
    final available = size.height - padding.vertical - kToolbarHeight - 24;
    return Center(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: available.clamp(160.0, size.height)),
        child: preview,
      ),
    );
  }

  Future<void> _showExpandedPreview(LocalVideoTrack track) => showDialog<void>(
    context: context,
    builder: (dialogContext) => Dialog.fullscreen(
      backgroundColor: Colors.black,
      child: Stack(
        fit: StackFit.expand,
        children: [
          Center(
            child: AspectRatio(
              aspectRatio: _previewAspectRatio(dialogContext),
              child: VideoTrackRenderer(track, fit: VideoViewFit.contain),
            ),
          ),
          Positioned(
            top: 8,
            right: 8,
            child: SafeArea(
              child: IconButton.filledTonal(
                tooltip: MaterialLocalizations.of(dialogContext)
                    .closeButtonTooltip,
                onPressed: () => Navigator.of(dialogContext).pop(),
                icon: const Icon(Icons.close),
              ),
            ),
          ),
        ],
      ),
    ),
  );

  String _statusLabel(SessionLifecycleStatus status, AppLocalizations strings) {
    // Converts the internal status into readable text.
    switch (status) {
      // Evaluates the current lifecycle state.
      case SessionLifecycleStatus.idle: // Handles the initial state.
        return strings.get('idle'); // Indicates no active session.
      case SessionLifecycleStatus
          .creatingSession: // Handles FastAPI session creation.
        return strings.get(
          'creatingSession',
        ); // Indicates backend authorization is in progress.
      case SessionLifecycleStatus.connecting: // Handles connection startup.
        return strings.get(
          'connecting',
        ); // Indicates the camera is not yet confirmed live.
      case SessionLifecycleStatus
          .streaming: // Handles successful camera publication.
        return strings.get('live'); // Indicates the camera is publishing video.
      case SessionLifecycleStatus
          .reconnecting: // Handles temporary connection loss.
        return strings.get(
          'reconnecting',
        ); // Indicates recovery is in progress.
      case SessionLifecycleStatus
          .stopping: // Handles camera or session shutdown.
        return strings.get('stopping'); // Indicates cleanup is in progress.
      case SessionLifecycleStatus.stopped: // Handles completed local shutdown.
        return strings.get(
          'stopped',
        ); // Indicates the camera is no longer publishing.
      case SessionLifecycleStatus.error: // Handles failed operations.
        return strings.get(
          'connectionFailed',
        ); // Indicates that streaming failed.
    } // Ends the status switch.
  } // Ends status-label conversion.

  @override // Overrides Flutter's widget rendering method.
  Widget build(BuildContext context) {
    // Builds the screen from current Riverpod states.
    final auth = ref.watch(
      backendAuthControllerProvider,
    ); // Observes backend authentication changes.
    final strings = AppLocalizations.of(context);
    final session = ref.watch(
      sessionLifecycleControllerProvider,
    ); // Observes streaming session changes.
    final connection = ref.watch(
      runtimeConnectionConfigProvider,
    ); // Observes the phone's saved FastAPI and LiveKit endpoints.
    final backendConfigured = connection.backendBaseUrl.isNotEmpty;

    final signedIn =
        auth.status ==
        BackendAuthStatus.signedIn; // Checks whether the user has signed in.
    final signingIn =
        auth.status ==
        BackendAuthStatus
            .signingIn; // Checks whether authentication is running.

    final busy =
        session.status ==
            SessionLifecycleStatus.creatingSession || // Blocks Start during backend session creation.
        session.status ==
            SessionLifecycleStatus
                .connecting || // Blocks Start during LiveKit connection.
        session.status ==
            SessionLifecycleStatus
                .reconnecting || // Blocks Start during SDK reconnection.
        session.status ==
            SessionLifecycleStatus
                .stopping; // Blocks Start during session cleanup.

    final live =
        session.status ==
            SessionLifecycleStatus
                .streaming && // Requires the streaming lifecycle state.
        session.videoTrack !=
            null; // Also requires an available published camera track.

    final canStart =
        signedIn && // Requires backend authentication.
        backendConfigured && // Requires a saved FastAPI server URL.
        session.sessionId ==
            null && // Prevents another session while one is active.
        !busy; // Prevents overlapping operations.

    final canResume =
        signedIn && // Requires an authenticated user.
        session.sessionId !=
            null && // Requires an existing authorized backend session.
        session.status ==
            SessionLifecycleStatus
                .stopped; // Allows manual resume only after camera-only Stop.

    final canStopCamera =
        session.sessionId != null && // Requires a session that owns the camera.
        (session.status ==
                SessionLifecycleStatus
                    .streaming || // Allows Stop during active video.
            session.status ==
                SessionLifecycleStatus
                    .connecting || // Allows Stop during connection.
            session.status ==
                SessionLifecycleStatus
                    .reconnecting); // Allows Stop during reconnection.

    final canStopSession =
        !busy || // Allows normal Stop when no operation blocks the screen.
        session.status !=
            SessionLifecycleStatus
                .stopping; // Also allows cancellation during session creation.

    return Scaffold(
      // Creates the page structure.
      appBar: AppBar(
        title: Text(strings.get('cameraSession')),
      ), // Displays the page title.
      body: SafeArea(
        // Keeps controls inside the visible Android screen area.
        child: SingleChildScrollView(
          // Allows scrolling on small phones.
          padding: const EdgeInsets.all(24), // Adds spacing around the content.
          child: Column(
            // Arranges screen elements vertically.
            spacing: 10, // Keeps stacked buttons from touching.
            crossAxisAlignment: CrossAxisAlignment
                .stretch, // Makes controls use available width.
            children: [
              // Begins the screen content.
              Icon(
                // Displays the current camera status icon.
                live
                    ? Icons.videocam
                    : Icons.videocam_off, // Uses a camera icon only while live.
                size: 64, // Makes the icon easy to recognize.
                color: live
                    ? AppColors.cyan
                    : AppColors.muted, // Uses cyan only for confirmed video.
              ), // Ends the camera icon.

              const SizedBox(height: 16), // Adds vertical spacing.

              Semantics(
                // Announces status updates to accessibility services.
                liveRegion:
                    true, // Allows screen readers to announce status changes.
                label:
                    '${strings.get('status')}: ${_statusLabel(session.status, strings)}',
                excludeSemantics: true,
                child: Text(
                  // Displays the current lifecycle state.
                  '${strings.get('status')}: ${_statusLabel(session.status, strings)}', // Converts the internal state into readable text.
                  textAlign: TextAlign.center, // Centers the status.
                  style: Theme.of(context)
                      .textTheme
                      .titleLarge, // Uses the theme's heading style.
                ), // Ends the status text.
              ), // Ends accessibility wrapper.

              const SizedBox(height: 16), // Adds vertical spacing.

              if (!backendConfigured) // Shows a warning if pairing is missing.
                Text(
                  strings.get('cameraNotConfigured'),
                ), // Explains missing configuration.

              if (!signedIn) ...[
                // Displays the login form until authentication succeeds.
                const SizedBox(height: 16), // Adds spacing before login.
                TextField(
                  // Creates the backend login email field.
                  controller:
                      _emailController, // Connects the email input controller.
                  keyboardType: TextInputType
                      .emailAddress, // Displays an email-friendly keyboard.
                  autocorrect: false, // Prevents email autocorrection.
                  decoration: InputDecoration(
                    // Configures the field appearance.
                    labelText: strings.get(
                      'backendEmail',
                    ), // Explains the expected input.
                    border: OutlineInputBorder(), // Adds a visible text-field border.
                  ), // Ends input decoration.
                  enabled: !signingIn, // Prevents editing during login.
                ), // Ends email field.

                const SizedBox(height: 12), // Separates the login fields.

                TextField(
                  // Creates the backend login password field.
                  controller: _passwordController, // Connects the password input controller.
                  obscureText: true, // Hides password characters.
                  autocorrect: false, // Disables password autocorrection.
                  enableSuggestions: false, // Disables password suggestions.
                  decoration: InputDecoration(
                    // Configures the field appearance.
                    labelText: strings.get(
                      'backendPassword',
                    ), // Explains the expected input.
                    border: OutlineInputBorder(), // Adds a visible border.
                  ), // Ends input decoration.
                  enabled: !signingIn, // Prevents editing during login.
                ), // Ends password field.

                if (_creatingAccount) ...[
                  // Repeats the password so a typo cannot lock the user out.
                  TextField(
                    controller: _confirmController,
                    obscureText: true,
                    autocorrect: false,
                    enableSuggestions: false,
                    decoration: InputDecoration(
                      labelText: strings.get('confirmPassword'),
                      helperText: strings.get('passwordRule'),
                      border: const OutlineInputBorder(),
                    ),
                    enabled: !signingIn,
                  ),
                ],

                const SizedBox(
                  height: 12,
                ), // Adds spacing before the login button.

                FilledButton(
                  // Creates the login (or account creation) action button.
                  onPressed:
                      signingIn ||
                          !backendConfigured // Checks whether login may start.
                      ? null // Disables login when configuration is missing or a login is active.
                      : () => unawaited(
                          _creatingAccount ? _register() : _signIn(),
                        ), // Starts the authenticated FastAPI login.
                  child: Text(
                    _creatingAccount
                        ? (signingIn
                              ? strings.get('creatingAccount')
                              : strings.get('createAccount'))
                        : (signingIn
                              ? strings.get('signingIn')
                              : strings.get('signIn')),
                  ), // Displays the appropriate button label.
                ), // Ends login button.

                TextButton(
                  // Switches between signing in and creating an account.
                  onPressed: signingIn ? null : _toggleCreateAccount,
                  child: Text(
                    _creatingAccount
                        ? strings.get('haveAccount')
                        : strings.get('createAccountPrompt'),
                  ),
                ),

                if ((_localAuthError ?? auth.errorMessage) !=
                    null) // Displays expected backend login errors.
                  Text(
                    // Shows the readable authentication error.
                    _localizedSessionMessage(
                      (_localAuthError ?? auth.errorMessage)!,
                      strings,
                    ), // Uses a localized safe message.
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ), // Uses the error color.
                  ), // Ends authentication error text.
              ] else ...[
                // Displays authenticated session controls.
                Text(
                  strings.get('signedIn'),
                ), // Confirms successful backend authentication.

                const SizedBox(
                  height: 12,
                ), // Adds spacing before the logout button.

                OutlinedButton(
                  // Creates the logout action.
                  onPressed:
                      session.status ==
                          SessionLifecycleStatus
                              .stopping // Checks whether termination is underway.
                      ? null // Prevents logout from racing with session cleanup.
                      : () => unawaited(_signOut()), // Terminates the session before clearing authentication.
                  child: Text(
                    strings.get('signOut'),
                  ), // Labels the logout operation.
                ), // Ends logout button.
              ], // Ends the authentication section.

              const SizedBox(
                height: 20,
              ), // Separates login and session details.

              if (session.sessionId != null) ...[
                // Displays information only when a session exists.
                SelectableText(
                  strings
                      .get('sessionId')
                      .replaceFirst('{id}', session.sessionId!),
                ), // Shows the backend-issued session UUID.
                const SizedBox(height: 6), // Adds spacing between identifiers.
                SelectableText(
                  strings
                      .get('liveKitRoom')
                      .replaceFirst(
                        '{room}',
                        session.roomName ?? strings.get('unknown'),
                      ),
                ), // Shows the authorized room identity.
                if (session.backendStatus !=
                    null) // Displays a known canonical backend state.
                  Text(
                    strings
                        .get('backendState')
                        .replaceFirst('{state}', session.backendStatus!),
                  ), // Separates backend lifecycle from local camera state.
              ], // Ends session information.

              const SizedBox(height: 16), // Adds spacing before camera preview.

              if (live) // Renders the camera preview only when video is confirmed.
                _fitPreviewToScreen(
                  context,
                  AspectRatio(
                  // Matches the phone's orientation so portrait video uses the full width.
                  aspectRatio: _previewAspectRatio(context),
                  child: ClipRRect(
                    // Clips the preview to rounded corners.
                    borderRadius: BorderRadius.circular(
                      12,
                    ), // Defines the rounded corners.
                    child: ColoredBox(
                      color: Colors.black,
                      child: Stack(
                        fit: StackFit.expand,
                        children: [
                          VideoTrackRenderer(
                            session.videoTrack!,
                            fit: VideoViewFit.contain,
                          ), // Keeps the whole scene visible without cropping.
                          Positioned(
                            top: 8,
                            right: 8,
                            child: IconButton.filledTonal(
                              tooltip: 'Expand camera preview',
                              onPressed: () => unawaited(
                                _showExpandedPreview(session.videoTrack!),
                              ),
                              icon: const Icon(Icons.fullscreen),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ), // Ends the rounded preview.
                ), // Ends video aspect ratio.
                ), // Ends the screen-fitting wrapper.

              if (session.status ==
                  SessionLifecycleStatus
                      .reconnecting) // Shows feedback while LiveKit recovers.
                Semantics(
                  liveRegion: true,
                  child: Text(strings.get('connectionInterrupted')),
                ), // Explains the temporary interruption.

              if (session.errorMessage !=
                  null) // Displays controller-reported session failures.
                Text(
                  // Shows the safe streaming error.
                  _localizedSessionMessage(
                    session.errorMessage!,
                    strings,
                  ), // Uses a localized safe message.
                  style: TextStyle(
                    color: Theme.of(context).colorScheme.error,
                  ), // Uses the theme's error color.
                ), // Ends streaming error display.

              const SizedBox(
                height: 20,
              ), // Adds spacing before streaming controls.

              if (canStart) // Shows Start only when a new authorized session can be created.
                FilledButton.icon(
                  // Creates the Start Camera button.
                  onPressed: () => unawaited(
                    _sessionController.startSession(),
                  ), // Requests backend session creation and camera publishing.
                  icon: const Icon(Icons.play_arrow), // Displays a start icon.
                  label: Text(
                    strings.get('startCamera'),
                  ), // Labels the operation.
                ), // Ends the Start button.

              if (canResume) // Shows Resume only for an existing stopped camera session.
                FilledButton.icon(
                  // Creates the manual Resume Camera button.
                  onPressed: () => unawaited(
                    _sessionController.resumeCamera(),
                  ), // Reuses the existing session without creating another.
                  icon: const Icon(Icons.videocam), // Displays a camera icon.
                  label: Text(
                    strings.get('resumeCamera'),
                  ), // Explains the manual restart action.
                ), // Ends the Resume button.

              if (canStopCamera) // Shows camera-only Stop when streaming or connecting.
                OutlinedButton.icon(
                  // Creates the Stop Camera button.
                  onPressed: () => unawaited(
                    _sessionController.stopCamera(),
                  ), // Stops local publication while retaining the session.
                  icon: const Icon(
                    Icons.videocam_off,
                  ), // Displays a camera-off icon.
                  label: Text(
                    strings.get('stopCamera'),
                  ), // Labels camera-only shutdown.
                ), // Ends Stop Camera button.

              if (live) // Keeps the camera screen in the navigation stack while asking a question.
                OutlinedButton.icon(
                  onPressed: () {
                    Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => const VoiceQuestionScreen(),
                      ),
                    );
                  },
                  icon: const Icon(Icons.mic),
                  label: Text(strings.get('askVoiceQuestion')),
                ),

              if (session.sessionId !=
                      null || // Shows full Stop when a backend session exists.
                  session.status == SessionLifecycleStatus.creatingSession) // Also allows canceling session creation.
                FilledButton.icon(
                  // Creates the full Stop Session button.
                  onPressed:
                      canStopSession // Checks whether full termination is already running.
                      ? () =>
                            unawaited(
                              _sessionController.stopSession(),
                            ) // Requests camera and backend termination.
                      : null, // Disables duplicate termination while stopping.
                  icon: const Icon(Icons.stop), // Displays a stop icon.
                  label: Text(
                    strings.get('stopSession'),
                  ), // Labels full session termination.
                ), // Ends Stop Session button.

              if (busy) // Shows progress feedback during active session transitions.
                const Padding(
                  // Adds spacing around the progress indicator.
                  padding: EdgeInsets.all(16), // Provides comfortable padding.
                  child: Center(
                    child: CircularProgressIndicator(),
                  ), // Displays a loading indicator.
                ), // Ends progress indicator.

              const SizedBox(height: 16), // Adds bottom spacing.
              Text(
                // Explains how streaming credentials are obtained.
                strings.get(
                  'streamingHelp',
                ), // Describes the production behavior.
                textAlign: TextAlign.center, // Centers the explanation.
              ), // Ends explanatory text.
            ], // Ends the screen content.
          ), // Ends the column.
        ), // Ends the scroll view.
      ), // Ends SafeArea.
    ); // Ends Scaffold.
  } // Ends the build method.
} // Ends the private screen state.
