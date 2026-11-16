import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart'; // Provides ProviderScope for testing.
import 'package:flutter_test/flutter_test.dart'; // Provides Flutter widget-testing tools.
import 'package:shared_preferences/shared_preferences.dart';
import 'package:visionassist/main.dart'; // Imports our application.

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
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
      find.text('Status: Idle'),
      findsOneWidget,
    ); // Checks the initial streaming state.
    expect(
      find.text('Backend email'),
      findsOneWidget,
    ); // Checks the development-token field.
    expect(
      find.text('Sign In'),
      findsOneWidget,
    ); // Checks that the Start button is present.
  });

  testWidgets('Settings changes the app language and persists the selection', (
    tester,
  ) async {
    await tester.pumpWidget(const ProviderScope(child: VisionAssistApp()));
    await tester.tap(find.byTooltip('Open settings'));
    await tester.pumpAndSettle();

    expect(find.text('Language'), findsWidgets);
    await tester.tap(find.byType(DropdownButtonFormField<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Français').last);
    await tester.pumpAndSettle();
    expect(find.text('Paramètres'), findsWidgets);
    expect(find.text('Langue'), findsWidgets);
    expect(
      (await SharedPreferences.getInstance()).getString(
        'visionassist.ui_language',
      ),
      'fr',
    );
  });
}
