import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:visionassist/main.dart';

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('Camera screen can switch to Create account and back', (
    tester,
  ) async {
    await tester.pumpWidget(const ProviderScope(child: VisionAssistApp()));
    await tester.ensureVisible(find.text('Start camera'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Start camera'));
    await tester.pumpAndSettle();

    // Sign in stays the default.
    expect(find.widgetWithText(ElevatedButton, 'Sign in'), findsOneWidget);
    expect(find.text('Confirm password'), findsNothing);

    final createPrompt = find.text('New here? Create an account');
    await tester.ensureVisible(createPrompt);
    await tester.tap(createPrompt);
    await tester.pumpAndSettle();

    expect(find.text('Create your account'), findsOneWidget);
    expect(find.text('Confirm password'), findsOneWidget);
    expect(
      find.widgetWithText(ElevatedButton, 'Create account'),
      findsOneWidget,
    );
    expect(find.widgetWithText(ElevatedButton, 'Sign in'), findsNothing);

    final backPrompt = find.text('I already have an account');
    await tester.ensureVisible(backPrompt);
    await tester.tap(backPrompt);
    await tester.pumpAndSettle();

    expect(find.widgetWithText(ElevatedButton, 'Sign in'), findsOneWidget);
    expect(find.text('Confirm password'), findsNothing);
  });
}
