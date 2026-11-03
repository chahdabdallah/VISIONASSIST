import 'dart:async'; // Provides unawaited for asynchronous cleanup.

import 'package:flutter/material.dart'; // Provides Flutter UI widgets.
import 'package:flutter_riverpod/flutter_riverpod.dart'; // Provides Riverpod integration.
import 'package:livekit_client/livekit_client.dart'; // Provides the LiveKit video renderer.

import '../config/app_config.dart'; // Provides the LiveKit server URL.
import '../services/streaming/livekit_streaming_service.dart'; // Provides streaming statuses.
import '../state/streaming_controller.dart'; // Provides the streaming controller.
import '../widgets/primary_button.dart'; // Provides our reusable button.

class CameraSessionScreen extends ConsumerStatefulWidget {
  // Defines the camera session screen.
  const CameraSessionScreen({super.key}); // Creates the screen.

  @override
  ConsumerState<CameraSessionScreen> createState() =>
      _CameraSessionScreenState(); // Creates the screen state.
}

class _CameraSessionScreenState extends ConsumerState<CameraSessionScreen> {
  // Stores the temporary development token.
  final TextEditingController _tokenController = TextEditingController();

  // Stores a reference to the streaming controller for cleanup.
  late final StreamingController _streamingController;

  @override
  void initState() {
    // Runs once when the screen is created.
    super.initState(); // Initializes the parent state.

    _streamingController = ref.read(
      streamingControllerProvider.notifier,
    ); // Retrieves the existing streaming controller.
  }

  @override
  void dispose() {
    // Runs when the user leaves the Camera Session screen.

    unawaited(
      _streamingController.stop(),
    ); // Requests camera shutdown without blocking Flutter disposal.

    _tokenController.clear(); // Clears the temporary development token.

    _tokenController.dispose(); // Releases the text controller.

    super.dispose(); // Completes Flutter cleanup.
  }

  String _statusLabel(StreamingStatus status) {
    // Converts streaming statuses into readable labels.
    switch (status) {
      case StreamingStatus.disconnected:
        return 'Disconnected'; // No active camera session.

      case StreamingStatus.connecting:
        return 'Connecting'; // Joining the LiveKit room.

      case StreamingStatus.connected:
        return 'Connected'; // Camera is publishing video.

      case StreamingStatus.reconnecting:
        return 'Reconnecting'; // LiveKit is recovering the connection.

      case StreamingStatus.failed:
        return 'Failed'; // Streaming encountered an error.
    }
  }

  Future<void> _startCamera() async {
    // Reads the development token from the input field.
    final token = _tokenController.text.trim();

    // Checks whether the token or LiveKit server URL is missing.
    if (AppConfig.livekitUrl.isEmpty || token.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        // Displays an explanation at the bottom of the screen.
        const SnackBar(
          content: Text(
            'Configure LiveKit and enter a valid development token.',
          ),
        ),
      );

      return; // Prevents starting without connection information.
    }

    // Starts the camera using our saved streaming controller.
    await _streamingController.start(
      serverUrl: AppConfig.livekitUrl, // Uses the configured LiveKit server.
      token: token, // Uses the entered development publisher token.
    );

    // We intentionally do not clear the token here.
    // It remains available for repeated Start/Stop tests.
  }

  @override
  Widget build(BuildContext context) {
    // Watches the latest streaming state from Riverpod.
    final streaming = ref.watch(streamingControllerProvider);

    final status = streaming.status; // Reads the connection status.

    // Determines whether the application is connecting or reconnecting.
    final isBusy =
        status == StreamingStatus.connecting ||
        status == StreamingStatus.reconnecting;

    // Checks whether streaming is active.
    final isConnected = status == StreamingStatus.connected;

    return Scaffold(
      // Creates the main page.
      appBar: AppBar(
        title: const Text('Camera Session'), // Displays the page title.
      ),

      body: SafeArea(
        // Keeps content away from Android system bars.
        child: Center(
          // Centers the interface.
          child: SingleChildScrollView(
            // Supports smaller screens and accessibility text sizes.
            padding: const EdgeInsets.all(24), // Adds spacing around the page.

            child: Column(
              // Arranges the elements vertically.
              mainAxisAlignment: MainAxisAlignment.center,
              crossAxisAlignment: CrossAxisAlignment.stretch,

              children: [
                // Displays a camera icon based on the streaming status.
                Icon(
                  isConnected
                      ? Icons.videocam
                      : Icons.videocam_off, // Changes icon when connected.

                  size: 72, // Makes the icon prominent.

                  color: isConnected
                      ? Colors.green.shade700
                      : Colors.blue.shade800, // Changes the icon color.
                ),

                const SizedBox(height: 20), // Adds vertical spacing.
                // Displays the screen heading.
                const Text(
                  'Camera Session',
                  textAlign: TextAlign.center, // Centers the heading.

                  style: TextStyle(
                    fontSize: 26, // Sets the heading size.
                    fontWeight: FontWeight.bold, // Makes it bold.
                  ),
                ),

                const SizedBox(height: 16), // Adds spacing.
                // Announces changes in connection status to screen readers.
                Semantics(
                  liveRegion: true, // Enables accessibility announcements.

                  child: Text(
                    'Status: ${_statusLabel(status)}', // Displays the status.
                    textAlign: TextAlign.center, // Centers the text.

                    style: const TextStyle(
                      fontSize: 20, // Makes status readable.
                      fontWeight: FontWeight.w600, // Emphasizes status.
                    ),
                  ),
                ),

                const SizedBox(height: 16), // Adds spacing.
                // Explains whether video is currently being published.
                Text(
                  isConnected
                      ? 'Rear-camera video is being published to LiveKit.'
                      : 'Connect to LiveKit to publish live video from your rear camera.',

                  textAlign: TextAlign.center, // Centers the explanation.
                ),

                const SizedBox(height: 24), // Adds spacing.
                // Displays the live camera preview when available.
                if (isConnected && streaming.videoTrack != null) ...[
                  SizedBox(
                    height: 240, // Defines the preview height.

                    child: ClipRRect(
                      // Adds rounded corners to the video preview.
                      borderRadius: BorderRadius.circular(12),

                      child: VideoTrackRenderer(
                        streaming.videoTrack!, // Displays the camera video.
                      ),
                    ),
                  ),

                  const SizedBox(height: 24), // Adds spacing.
                ] else if (isConnected) ...[
                  // Explains when connected without a camera track.
                  const Text(
                    'Connected, but no camera video track was found.',
                    textAlign: TextAlign.center,
                  ),

                  const SizedBox(height: 24), // Adds spacing.
                ],

                // Keeps the token field mounted while the camera is connected.
                Visibility(
                  visible: !isConnected, // Hides the field while streaming.
                  maintainState: true, // Keeps the field's state alive.

                  child: TextField(
                    controller: _tokenController, // Holds the entered token.

                    obscureText: true, // Hides the token characters.
                    autocorrect: false, // Disables autocorrection.
                    enableSuggestions: false, // Disables word suggestions.

                    decoration: const InputDecoration(
                      labelText: 'Development publisher token',
                      border: OutlineInputBorder(),
                      helperText: 'Temporary development testing only',
                    ),

                    enabled: !isBusy, // Disables editing during connection.
                  ),
                ),

                // Displays the Start button when not connected.
                if (!isConnected) ...[
                  const SizedBox(height: 16), // Adds spacing.

                  PrimaryButton(
                    label: 'Start Camera', // Sets the button label.
                    icon: Icons.camera_alt, // Displays a camera icon.

                    onPressed: isBusy
                        ? null
                        : _startCamera, // Starts the camera when ready.
                  ),
                ],

                // Displays the Stop button while connected.
                if (isConnected) ...[
                  PrimaryButton(
                    label: 'Stop Camera', // Sets the button label.
                    icon: Icons.stop, // Displays the stop icon.

                    onPressed: () =>
                        _streamingController.stop(), // Stops the stream.
                  ),
                ],

                // Displays an error if streaming fails.
                if (streaming.errorMessage != null) ...[
                  const SizedBox(height: 16), // Adds spacing.

                  Text(
                    streaming.errorMessage!, // Shows the current error.
                    textAlign: TextAlign.center, // Centers the error text.

                    style: TextStyle(
                      color: Theme.of(context)
                          .colorScheme
                          .error, // Uses the theme's error color.

                      fontSize: 18, // Keeps the error readable.
                    ),
                  ),
                ],

                const SizedBox(height: 24), // Adds spacing.
                // Reminds developers that server secrets must stay private.
                const Text(
                  'Only short-lived publisher tokens are accepted for development testing. Do not enter server API secrets.',
                  textAlign: TextAlign.center,
                  style: TextStyle(fontSize: 14),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
