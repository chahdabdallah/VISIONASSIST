import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart'; // Provides ProviderScope for testing.
import 'package:flutter_test/flutter_test.dart'; // Provides Flutter widget-testing tools.
import 'package:shared_preferences/shared_preferences.dart';
import 'package:visionassist/main.dart'; // Imports our application.

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('Home screen displays required content', (tester) async {
    await tester.pumpWidget(const ProviderScope(child: VisionAssistApp()));

    expect(find.text('VISIONASSIST'), findsOneWidget); // Brand name.
    expect(find.text('Your visual assistant'), findsOneWidget); // Headline.
    expect(find.text('Start camera'), findsOneWidget); // Main action.
    expect(find.byTooltip('Open settings'), findsOneWidget);
    // No developer wording on the phone.
    expect(find.textContaining('FastAPI'), findsNothing);
    expect(find.textContaining('LiveKit'), findsNothing);
  });

  testWidgets('Camera screen asks the user to sign in first', (tester) async {
    await tester.pumpWidget(const ProviderScope(child: VisionAssistApp()));
    await tester.ensureVisible(find.text('Start camera'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Start camera'));
    await tester.pumpAndSettle();

    expect(find.text('Welcome back'), findsOneWidget);
    expect(find.text('Email'), findsOneWidget);
    expect(find.text('Password'), findsOneWidget);
    expect(find.widgetWithText(ElevatedButton, 'Sign in'), findsOneWidget);
    expect(find.text('New here? Create an account'), findsOneWidget);
    expect(find.textContaining('Session ID'), findsNothing);
  });

  testWidgets('Settings changes the app language and persists the selection', (
    tester,
  ) async {
    await tester.pumpWidget(const ProviderScope(child: VisionAssistApp()));
    await tester.tap(find.byTooltip('Open settings'));
    await tester.pumpAndSettle();

    expect(find.text('App language'), findsOneWidget);
    expect(find.text('English'), findsOneWidget);
    await tester.tap(find.text('Français'));
    await tester.pumpAndSettle();
    expect(find.text('Paramètres'), findsWidgets);
    expect(find.text('Langue de l’application'), findsOneWidget);
    expect(
      (await SharedPreferences.getInstance()).getString(
        'visionassist.ui_language',
      ),
      'fr',
    );
  });
}
