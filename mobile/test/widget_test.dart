import 'package:flutter_riverpod/flutter_riverpod.dart'; // Provides ProviderScope for testing.
import 'package:flutter_test/flutter_test.dart'; // Provides Flutter widget-testing tools.
import 'package:visionassist/main.dart'; // Imports our application.

void main() {
  // Defines the widget tests.
  testWidgets('Home screen displays required content', (tester) async {
    // Tests the Home screen.
    await tester.pumpWidget(
      const ProviderScope(child: VisionAssistApp()),
    ); // Launches the app in a test environment.

    expect(
      find.text('VISIONASSIST'),
      findsWidgets,
    ); // Checks the application title.
    expect(
      find.text('Your Visual Assistant'),
      findsOneWidget,
    ); // Checks the subtitle.
    expect(
      find.text('Start Camera'),
      findsOneWidget,
    ); // Checks the camera button.
    expect(
      find.text('Not connected'),
      findsOneWidget,
    ); // Checks the Home connection indicator.
  });

  testWidgets('Camera screen displays disconnected state', (tester) async {
    // Tests the Camera Session screen.
    await tester.pumpWidget(
      const ProviderScope(child: VisionAssistApp()),
    ); // Launches the app for testing.
    await tester.tap(find.text('Start Camera')); // Opens Camera Session.
    await tester.pumpAndSettle(); // Completes the navigation animation.

    expect(
      find.text('Status: Disconnected'),
      findsOneWidget,
    ); // Checks the initial streaming state.
    expect(
      find.text('Development publisher token'),
      findsOneWidget,
    ); // Checks the development-token field.
    expect(
      find.text('Start Camera'),
      findsOneWidget,
    ); // Checks that the Start button is present.
  });
}
