import 'dart:async'; // Provides unawaited for asynchronous button and cleanup actions.

import 'package:flutter/material.dart'; // Provides Flutter screen widgets.
import 'package:flutter_riverpod/flutter_riverpod.dart'; // Connects widgets to Riverpod state.
import 'package:livekit_client/livekit_client.dart'; // Provides the live camera video renderer.

import '../state/backend_auth_controller.dart'; // Provides backend login state and actions.
import '../app/app_localizations.dart';
import '../app/app_theme.dart'; // Provides the VISIONASSIST colour palette.
import '../state/runtime_connection_config_controller.dart'; // Provides saved runtime network settings.
import '../services/device/device_channel.dart'; // Vibration and shake-to-ask.
import '../state/helper_call_controller.dart'; // Provides the helper voice call state.
import '../state/voice_question_controller.dart'; // Starts a question after a shake.
import '../state/session_lifecycle_controller.dart'; // Provides streaming session state and actions.
import '../widgets/signal_widgets.dart'; // Provides the shared Signal design widgets.
import 'connection_setup_screen.dart'; // Lets the user pair this phone from an error.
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
  bool _showPassword = false; // Shows the typed password when the eye is tapped.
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
    final shakes = _shakeSubscription;
    _shakeSubscription = null;
    if (shakes != null) unawaited(shakes.cancel()); // Stops the motion sensor.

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
    ); // Observes the phone's saved server addresses.
    // Vibrations for going live / losing the connection, and shake-to-ask
    // only while the camera is live.
    ref.listen<SessionLifecycleViewState>(sessionLifecycleControllerProvider, (
      previous,
      next,
    ) {
      final wasLive = previous?.status == SessionLifecycleStatus.streaming;
      final isLive =
          next.status == SessionLifecycleStatus.streaming &&
          next.videoTrack != null;
      if (isLive && !wasLive) _vibrate(Haptics.live);
      if (wasLive &&
          (next.status == SessionLifecycleStatus.stopping ||
              next.status == SessionLifecycleStatus.stopped)) {
        _vibrate(Haptics.cameraStopped);
      }
      if (wasLive &&
          (next.status == SessionLifecycleStatus.reconnecting ||
              next.status == SessionLifecycleStatus.error)) {
        _vibrate(Haptics.connectionLost);
      }
      _syncShakeListener(isLive);
    });
    final backendConfigured = connection.backendBaseUrl.isNotEmpty;
    final signedIn = auth.status == BackendAuthStatus.signedIn;
    final signingIn = auth.status == BackendAuthStatus.signingIn;
    final busy =
        session.status == SessionLifecycleStatus.creatingSession ||
        session.status == SessionLifecycleStatus.connecting ||
        session.status == SessionLifecycleStatus.reconnecting ||
        session.status == SessionLifecycleStatus.stopping;
    final live =
        session.status == SessionLifecycleStatus.streaming &&
        session.videoTrack != null;
    final canStart =
        signedIn && backendConfigured && session.sessionId == null && !busy;
    final canResume =
        signedIn &&
        session.sessionId != null &&
        session.status == SessionLifecycleStatus.stopped;
    final canStopCamera =
        session.sessionId != null &&
        (session.status == SessionLifecycleStatus.streaming ||
            session.status == SessionLifecycleStatus.connecting ||
            session.status == SessionLifecycleStatus.reconnecting);
    final canStopSession =
        !busy || session.status != SessionLifecycleStatus.stopping;

    final Widget content;
    if (!signedIn) {
      content = _buildSignIn(strings, auth, signingIn, backendConfigured);
    } else if (session.status == SessionLifecycleStatus.error) {
      content = _buildError(strings, session, canStart, canStopSession);
    } else if (live) {
      content = _buildLive(strings, session, canStopCamera, canStopSession);
    } else if (busy ||
        session.status == SessionLifecycleStatus.streaming) {
      content = _buildConnecting(strings, session, canStopSession);
    } else if (session.sessionId != null) {
      content = _buildPaused(strings, canResume, canStopSession);
    } else {
      content = _buildReady(strings, canStart, backendConfigured);
    }

    return Scaffold(
      appBar: AppBar(
        leading: !signedIn && _creatingAccount
            ? BackButton(onPressed: signingIn ? null : _toggleCreateAccount)
            : null,
        title: Text(
          !signedIn
              ? (_creatingAccount
                    ? strings.get('createAccount')
                    : strings.get('signInTitle'))
              : strings.get('cameraTitle'),
        ),
        actions: [
          if (signedIn)
            IconButton(
              tooltip: strings.get('signOutLabel'),
              icon: const Icon(Icons.logout_rounded),
              onPressed: session.status == SessionLifecycleStatus.stopping
                  ? null
                  : () => unawaited(_signOut()),
            ),
        ],
      ),
      body: SafeArea(child: content),
    );
  }

  StreamSubscription<void>? _shakeSubscription;
  bool _voiceOpen = false;

  void _vibrate(List<int> pattern) {
    unawaited(ref.read(deviceChannelProvider).vibrate(pattern));
  }

  void _syncShakeListener(bool live) {
    if (live && _shakeSubscription == null) {
      _shakeSubscription = ref
          .read(deviceChannelProvider)
          .shakes()
          .listen((_) => _onShake(), onError: (Object _) {});
    } else if (!live && _shakeSubscription != null) {
      final shakes = _shakeSubscription!;
      _shakeSubscription = null;
      unawaited(shakes.cancel());
    }
  }

  /// Shake to ask: opens the question screen and starts recording.
  void _onShake() {
    final session = ref.read(sessionLifecycleControllerProvider);
    final live =
        session.status == SessionLifecycleStatus.streaming &&
        session.videoTrack != null;
    if (!mounted || !live || _voiceOpen) return;
    _openVoiceQuestion(startRecording: true);
  }

  void _openVoiceQuestion({bool startRecording = false}) {
    if (_voiceOpen) return;
    _voiceOpen = true;
    final route = Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => const VoiceQuestionScreen()),
    );
    unawaited(route.whenComplete(() => _voiceOpen = false));
    if (startRecording) {
      // Lets the screen open first; recording start vibrates the phone.
      unawaited(
        Future<void>.delayed(const Duration(milliseconds: 400), () {
          if (!mounted) return;
          unawaited(
            ref.read(voiceQuestionControllerProvider.notifier).startRecording(),
          );
        }),
      );
    }
  }

  void _openConnectionSetup() {
    Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => const ConnectionSetupScreen()),
    );
  }

  Widget _title(String text, {double size = 20, TextAlign? align}) => Text(
    text,
    textAlign: align ?? TextAlign.center,
    style: TextStyle(
      fontSize: size,
      fontWeight: FontWeight.w700,
      color: AppColors.text,
      height: 1.15,
    ),
  );

  Widget _hint(String text, {TextAlign? align}) => Text(
    text,
    textAlign: align ?? TextAlign.center,
    style: const TextStyle(
      fontSize: 15,
      height: 1.45,
      color: Color(0xFFA7AFBB),
    ),
  );

  Widget _pairFirstCard(AppLocalizations strings) => SignalCard(
    padding: const EdgeInsets.all(18),
    borderColor: const Color(0xFF5A4A22),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 14,
      children: [
        Row(
          children: [
            const Icon(Icons.qr_code_2_rounded, color: Color(0xFFF5C46B)),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                strings.get('pairFirst'),
                style: const TextStyle(
                  fontSize: 16,
                  height: 1.4,
                  color: AppColors.text,
                ),
              ),
            ),
          ],
        ),
        SignalSecondaryButton(
          label: strings.get('pairNow'),
          icon: Icons.qr_code_scanner_rounded,
          onPressed: _openConnectionSetup,
        ),
      ],
    ),
  );

  Widget _buildSignIn(
    AppLocalizations strings,
    BackendAuthState auth,
    bool signingIn,
    bool backendConfigured,
  ) {
    final error = _localAuthError ?? auth.errorMessage;
    return SignalFillScroll(
      children: [
        if (!backendConfigured) _pairFirstCard(strings),
        Padding(
          padding: const EdgeInsets.only(top: 12, bottom: 4),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 8,
            children: [
              _title(
                _creatingAccount
                    ? strings.get('createAccountTitle')
                    : strings.get('welcomeBack'),
                size: 30,
                align: TextAlign.start,
              ),
              Text(
                _creatingAccount
                    ? strings.get('createAccountSubtitle')
                    : strings.get('signInSubtitle'),
                style: const TextStyle(
                  fontSize: 17,
                  height: 1.45,
                  color: Color(0xFFB4BCC8),
                ),
              ),
            ],
          ),
        ),
        SignalField(
          label: strings.get('emailLabel'),
          controller: _emailController,
          icon: Icons.mail_outline_rounded,
          hint: strings.get('emailHint'),
          keyboardType: TextInputType.emailAddress,
          enabled: !signingIn,
        ),
        SignalField(
          label: strings.get('passwordLabel'),
          controller: _passwordController,
          icon: Icons.lock_outline_rounded,
          hint: _creatingAccount
              ? strings.get('newPasswordHint')
              : strings.get('passwordHint'),
          helper: _creatingAccount ? strings.get('passwordRule') : null,
          obscure: !_showPassword,
          enabled: !signingIn,
          trailing: IconButton(
            tooltip: _showPassword
                ? strings.get('hidePassword')
                : strings.get('showPassword'),
            icon: Icon(
              _showPassword
                  ? Icons.visibility_off_outlined
                  : Icons.visibility_outlined,
              color: const Color(0xFFB4BCC8),
            ),
            onPressed: () => setState(() => _showPassword = !_showPassword),
          ),
        ),
        if (_creatingAccount)
          SignalField(
            label: strings.get('confirmPassword'),
            controller: _confirmController,
            icon: Icons.lock_outline_rounded,
            hint: strings.get('confirmHint'),
            obscure: !_showPassword,
            enabled: !signingIn,
          ),
        const SizedBox(height: 2),
        SignalPrimaryButton(
          label: _creatingAccount
              ? (signingIn
                    ? strings.get('creatingAccount')
                    : strings.get('createAccount'))
              : (signingIn ? strings.get('signingIn') : strings.get('signIn')),
          onPressed: signingIn || !backendConfigured
              ? null
              : () => unawaited(_creatingAccount ? _register() : _signIn()),
        ),
        if (error != null)
          Semantics(
            liveRegion: true,
            child: Text(
              _localizedSessionMessage(error, strings),
              style: const TextStyle(
                fontSize: 15,
                height: 1.4,
                color: Color(0xFFFF9B9B),
              ),
            ),
          ),
        const Spacer(),
        if (!_creatingAccount)
          const Divider(height: 1, color: AppColors.line),
        SignalTextButton(
          label: _creatingAccount
              ? strings.get('haveAccount')
              : strings.get('createAccountPrompt'),
          onPressed: signingIn ? null : _toggleCreateAccount,
        ),
      ],
    );
  }

  Widget _cameraFrame({required Widget child, bool dashed = false}) =>
      SignalCameraPlaceholder(dashed: dashed, child: child);

  Widget _padded(List<Widget> children) => Padding(
    padding: const EdgeInsets.fromLTRB(24, 8, 24, 24),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: children,
    ),
  );

  Widget _buildReady(
    AppLocalizations strings,
    bool canStart,
    bool backendConfigured,
  ) {
    return _padded([
      Expanded(
        child: _cameraFrame(
          dashed: true,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            spacing: 14,
            children: [
              const SignalIconTile(
                icon: Icons.videocam_off_rounded,
                size: 84,
                iconSize: 38,
                color: Color(0xFFB4BCC8),
                circle: true,
              ),
              Semantics(
                liveRegion: true,
                child: _title(strings.get('cameraOff'), size: 19),
              ),
              _hint(strings.get('readyToStart')),
            ],
          ),
        ),
      ),
      const SizedBox(height: 16),
      if (!backendConfigured)
        _pairFirstCard(strings)
      else
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Icon(
              Icons.verified_user_outlined,
              size: 20,
              color: Color(0xFFB4BCC8),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                strings.get('facesBlurred'),
                style: const TextStyle(
                  fontSize: 15,
                  height: 1.45,
                  color: Color(0xFFB4BCC8),
                ),
              ),
            ),
          ],
        ),
      const SizedBox(height: 16),
      SignalPrimaryButton(
        label: strings.get('startCamera'),
        icon: Icons.videocam_rounded,
        onPressed: canStart
            ? () => unawaited(_sessionController.startSession())
            : null,
      ),
    ]);
  }

  Widget _buildConnecting(
    AppLocalizations strings,
    SessionLifecycleViewState session,
    bool canStopSession,
  ) {
    final stopping = session.status == SessionLifecycleStatus.stopping;
    final reconnecting = session.status == SessionLifecycleStatus.reconnecting;
    final title = stopping
        ? strings.get('stoppingTitle')
        : reconnecting
        ? strings.get('reconnectingTitle')
        : strings.get('connectingLaptop');
    final hint = stopping
        ? null
        : reconnecting
        ? strings.get('reconnectingHint')
        : strings.get('connectingHint');
    return _padded([
      Expanded(
        child: _cameraFrame(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            spacing: 28,
            children: [
              const SizedBox(
                width: 120,
                height: 120,
                child: Stack(
                  alignment: Alignment.center,
                  children: [
                    SizedBox.expand(
                      child: CircularProgressIndicator(
                        strokeWidth: 3,
                        color: AppColors.violet,
                        backgroundColor: AppColors.line,
                      ),
                    ),
                    SignalIconTile(
                      icon: Icons.videocam_rounded,
                      size: 52,
                      iconSize: 26,
                      circle: true,
                    ),
                  ],
                ),
              ),
              Column(
                mainAxisSize: MainAxisSize.min,
                spacing: 8,
                children: [
                  Semantics(liveRegion: true, child: _title(title)),
                  if (hint != null) _hint(hint),
                ],
              ),
            ],
          ),
        ),
      ),
      if (!stopping) ...[
        const SizedBox(height: 16),
        SignalSecondaryButton(
          label: strings.get('cancel'),
          onPressed: canStopSession
              ? () => unawaited(_sessionController.stopSession())
              : null,
        ),
      ],
    ]);
  }

  Widget _livePreview(
    AppLocalizations strings,
    LocalVideoTrack track, {
    bool helperOn = false,
    String? helperMessage,
  }) {
    return Semantics(
      label: strings.get('cameraPreview'),
      image: true,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(28),
        child: ColoredBox(
          color: Colors.black,
          child: Stack(
            fit: StackFit.expand,
            children: [
              VideoTrackRenderer(track, fit: VideoViewFit.cover),
              Positioned(
                left: 14,
                top: 14,
                child: Semantics(
                  liveRegion: true,
                  label:
                      '${strings.get('status')}: ${_statusLabel(SessionLifecycleStatus.streaming, strings)}',
                  excludeSemantics: true,
                  child: SignalLivePill(label: strings.get('liveBadge')),
                ),
              ),
              if (helperMessage != null)
                Positioned(
                  left: 12,
                  right: 12,
                  bottom: 12,
                  child: Container(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 14),
                    decoration: BoxDecoration(
                      color: const Color(0xF22B2147),
                      borderRadius: BorderRadius.circular(18),
                      border: Border.all(color: AppColors.violet),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Row(
                          children: [
                            const Icon(
                              Icons.chat_bubble_outline_rounded,
                              size: 18,
                              color: AppColors.violet,
                            ),
                            const SizedBox(width: 8),
                            Text(
                              strings.get('helperSays'),
                              style: const TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w700,
                                letterSpacing: 0.8,
                                color: AppColors.violet,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 6),
                        Text(
                          helperMessage,
                          maxLines: 4,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 20,
                            height: 1.3,
                            fontWeight: FontWeight.w700,
                            color: AppColors.text,
                          ),
                        ),
                      ],
                    ),
                  ),
                )
              else if (helperOn)
                Positioned(
                  left: 14,
                  bottom: 14,
                  right: 14,
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: Semantics(
                      liveRegion: true,
                      child: SignalChip(
                        label: strings.get('helperOnLine'),
                        icon: Icons.record_voice_over_rounded,
                        foreground: const Color(0xFFDCC4FF),
                        background: const Color(0xE62B2147),
                      ),
                    ),
                  ),
                ),
              Positioned(
                top: 12,
                right: 12,
                child: IconButton.filledTonal(
                  tooltip: strings.get('fullScreen'),
                  style: IconButton.styleFrom(
                    backgroundColor: AppColors.ink.withValues(alpha: 0.72),
                    foregroundColor: AppColors.text,
                  ),
                  onPressed: () => unawaited(_showExpandedPreview(track)),
                  icon: const Icon(Icons.fullscreen_rounded),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _askButton(AppLocalizations strings) {
    return Semantics(
      button: true,
      label: strings.get('askVoiceQuestion'),
      excludeSemantics: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(56),
        onTap: _openVoiceQuestion,
        child: Padding(
          padding: const EdgeInsets.all(8),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 96,
                height: 96,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: AppColors.gradient,
                  boxShadow: [
                    BoxShadow(
                      color: const Color(0xFF7E8BFF).withValues(alpha: 0.35),
                      blurRadius: 40,
                      offset: const Offset(0, 14),
                    ),
                  ],
                ),
                child: const Icon(
                  Icons.mic_rounded,
                  size: 44,
                  color: AppColors.ink,
                ),
              ),
              const SizedBox(width: 16),
              // Takes only the width that is left, so a large phone text
              // size wraps the words instead of overflowing.
              Flexible(
                child: Text(
                  strings.get('askAQuestion'),
                  softWrap: true,
                  style: const TextStyle(
                    fontSize: 22,
                    height: 1.15,
                    fontWeight: FontWeight.w700,
                    color: AppColors.text,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildLive(
    AppLocalizations strings,
    SessionLifecycleViewState session,
    bool canStopCamera,
    bool canStopSession,
  ) {
    final call = ref.watch(helperCallControllerProvider);
    final talk = _TalkToggle(
      call: call,
      strings: strings,
      onPressed: () => unawaited(
        ref.read(helperCallControllerProvider.notifier).toggleMicrophone(),
      ),
    );
    final pause = SignalSecondaryButton(
      label: strings.get('pause'),
      icon: Icons.pause_rounded,
      onPressed: canStopCamera
          ? () => unawaited(_sessionController.stopCamera())
          : null,
    );
    final end = SignalSecondaryButton(
      label: strings.get('endShort'),
      icon: Icons.close_rounded,
      color: const Color(0xFFFFB1B1),
      onPressed: canStopSession
          ? () => unawaited(_sessionController.stopSession())
          : null,
    );
    final preview = _livePreview(
      strings,
      session.videoTrack!,
      helperOn: call.helperTalking || call.helperMicrophoneOn,
      helperMessage: call.helperMessage,
    );
    final callError = call.errorMessage == null
        ? null
        : Semantics(
            liveRegion: true,
            child: Text(
              _localizedCallMessage(call.errorMessage!, strings),
              textAlign: TextAlign.center,
              style: const TextStyle(
                fontSize: 15,
                height: 1.4,
                color: Color(0xFFFF9B9B),
              ),
            ),
          );
    if (MediaQuery.orientationOf(context) == Orientation.landscape) {
      // Landscape: preview on the left, controls on the right.
      return Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(child: preview),
            const SizedBox(width: 16),
            SizedBox(
              width: 300,
              child: SingleChildScrollView(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 12,
                  children: [
                    Center(child: _askButton(strings)),
                    talk,
                    pause,
                    end,
                    if (callError != null) callError,
                  ],
                ),
              ),
            ),
          ],
        ),
      );
    }
    return _padded([
      Expanded(child: preview),
      const SizedBox(height: 12),
      Center(child: _askButton(strings)),
      const SizedBox(height: 12),
      talk,
      const SizedBox(height: 10),
      Row(
        children: [
          Expanded(child: pause),
          const SizedBox(width: 12),
          Expanded(child: end),
        ],
      ),
      if (callError != null) ...[const SizedBox(height: 10), callError],
    ]);
  }

  Widget _buildPaused(
    AppLocalizations strings,
    bool canResume,
    bool canStopSession,
  ) {
    return _padded([
      Expanded(
        child: _cameraFrame(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            spacing: 14,
            children: [
              const SignalIconTile(
                icon: Icons.pause_rounded,
                size: 84,
                iconSize: 38,
                color: AppColors.text,
                circle: true,
              ),
              Semantics(
                liveRegion: true,
                child: _title(strings.get('cameraPaused')),
              ),
              _hint(strings.get('sessionStillOpen')),
            ],
          ),
        ),
      ),
      const SizedBox(height: 16),
      SignalPrimaryButton(
        label: strings.get('resumeCameraShort'),
        icon: Icons.play_arrow_rounded,
        onPressed: canResume
            ? () => unawaited(_sessionController.resumeCamera())
            : null,
      ),
      const SizedBox(height: 14),
      SignalSecondaryButton(
        label: strings.get('endSession'),
        icon: Icons.close_rounded,
        color: const Color(0xFFFFB1B1),
        onPressed: canStopSession
            ? () => unawaited(_sessionController.stopSession())
            : null,
      ),
    ]);
  }

  Widget _buildError(
    AppLocalizations strings,
    SessionLifecycleViewState session,
    bool canStart,
    bool canStopSession,
  ) {
    final message = session.errorMessage;
    final permission =
        message == 'Camera permission is required to start streaming.';
    final sessionOpen = session.sessionId != null;
    final title = permission
        ? strings.get('cameraPermissionTitle')
        : sessionOpen
        ? strings.get('somethingWrong')
        : strings.get('cantReach');
    final hint = permission
        ? strings.get('cameraPermission')
        : sessionOpen && message != null
        ? _localizedSessionMessage(message, strings)
        : strings.get('cantReachHint');
    return _padded([
      Expanded(
        child: Center(
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              spacing: 18,
              children: [
                Container(
                  width: 110,
                  height: 110,
                  decoration: BoxDecoration(
                    color: const Color(0xFF2A1719),
                    shape: BoxShape.circle,
                    border: Border.all(
                      color: const Color(0xFF5A2A2E),
                      width: 1.5,
                    ),
                  ),
                  child: Icon(
                    permission
                        ? Icons.no_photography_outlined
                        : Icons.wifi_off_rounded,
                    size: 48,
                    color: const Color(0xFFFF9B9B),
                  ),
                ),
                Semantics(liveRegion: true, child: _title(title, size: 28)),
                Text(
                  hint,
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                    fontSize: 17,
                    height: 1.5,
                    color: Color(0xFFB4BCC8),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
      const SizedBox(height: 14),
      if (sessionOpen)
        SignalPrimaryButton(
          label: strings.get('endSession'),
          icon: Icons.close_rounded,
          onPressed: canStopSession
              ? () => unawaited(_sessionController.stopSession())
              : null,
        )
      else
        SignalPrimaryButton(
          label: strings.get('tryAgain'),
          icon: Icons.refresh_rounded,
          onPressed: canStart
              ? () => unawaited(_sessionController.startSession())
              : null,
        ),
      const SizedBox(height: 14),
      SignalSecondaryButton(
        label: strings.get('checkConnection'),
        icon: Icons.wifi_rounded,
        onPressed: _openConnectionSetup,
      ),
    ]);
  }
} // Ends the private screen state.

String _localizedCallMessage(String message, AppLocalizations strings) =>
    switch (message) {
      'Microphone permission is required to talk to your helper.' =>
        strings.get('micPermissionCall'),
      _ => strings.get('micUnavailable'),
    };

/// Mute / unmute button for the helper voice call. Starts muted.
class _TalkToggle extends StatelessWidget {
  const _TalkToggle({
    required this.call,
    required this.strings,
    required this.onPressed,
  });

  final HelperCallState call;
  final AppLocalizations strings;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    // During a question, or while the helper talks, the button shows what
    // happens afterwards.
    final on = call.pausedForQuestion || call.helperTalking
        ? call.microphoneWillResume
        : call.microphoneOn;
    return Semantics(
      button: true,
      toggled: on,
      label: on
          ? strings.get('micOnSemantics')
          : strings.get('micOffSemantics'),
      excludeSemantics: true,
      child: SizedBox(
        height: 56,
        width: double.infinity,
        child: OutlinedButton.icon(
          onPressed: call.busy ? null : onPressed,
          style: on
              ? OutlinedButton.styleFrom(
                  backgroundColor: const Color(0xFF122329),
                  foregroundColor: AppColors.cyan,
                  side: const BorderSide(color: AppColors.cyan, width: 1.5),
                )
              : null,
          icon: Icon(
            on ? Icons.mic_rounded : Icons.mic_off_rounded,
            size: 22,
          ),
          label: Text(
            on ? strings.get('muteShort') : strings.get('talkShort'),
            overflow: TextOverflow.ellipsis,
          ),
        ),
      ),
    );
  }
}
