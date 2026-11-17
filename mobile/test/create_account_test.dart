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
    await tester.tap(find.text('Start Camera'));
    await tester.pumpAndSettle();

    // Sign In stays the default.
    expect(find.text('Sign In'), findsOneWidget);
    expect(find.text('Confirm password'), findsNothing);

    final createPrompt = find.text('New here? Create an account');
    await tester.ensureVisible(createPrompt);
    await tester.tap(createPrompt);
    await tester.pumpAndSettle();

    expect(find.text('Confirm password'), findsOneWidget);
    expect(find.text('Create account'), findsOneWidget);
    expect(find.text('Sign In'), findsNothing);

    final backPrompt = find.text('I already have an account');
    await tester.ensureVisible(backPrompt);
    await tester.tap(backPrompt);
    await tester.pumpAndSettle();

    expect(find.text('Sign In'), findsOneWidget);
    expect(find.text('Confirm password'), findsNothing);
  });

}
