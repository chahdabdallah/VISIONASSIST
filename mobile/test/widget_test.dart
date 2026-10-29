import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:visionassist/main.dart';

void main() {
  testWidgets('Home screen displays required content', (tester) async {
    await tester.pumpWidget(const ProviderScope(child: VisionAssistApp()));

    expect(find.text('VISIONASSIST'), findsWidgets);
    expect(find.text('Your Visual Assistant'), findsOneWidget);
    expect(
      find.text('Describe your surroundings through voice.'),
      findsOneWidget,
    );
    expect(find.text('Start Camera'), findsOneWidget);
    expect(find.text('Not connected'), findsOneWidget);
  });

  testWidgets('Start Camera opens placeholder screen', (tester) async {
    await tester.pumpWidget(const ProviderScope(child: VisionAssistApp()));

    await tester.tap(find.text('Start Camera'));
    await tester.pumpAndSettle();

    expect(find.text('Camera streaming is not implemented yet.'), findsNothing);

    expect(
      find.textContaining('Camera streaming is not implemented yet'),
      findsOneWidget,
    );
  });
}
