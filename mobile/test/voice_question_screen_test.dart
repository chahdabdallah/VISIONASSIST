import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:visionassist/screens/voice_question_screen.dart';

void main() {
  testWidgets('voice screen exposes accessible recording controls', (
    tester,
  ) async {
    await tester.pumpWidget(
      const ProviderScope(child: MaterialApp(home: VoiceQuestionScreen())),
    );
    expect(find.text('Ask a question'), findsOneWidget);
    // Short language labels that never wrap onto two lines.
    expect(find.text('Auto'), findsOneWidget);
    expect(find.text('EN'), findsOneWidget);
    expect(find.text('FR'), findsOneWidget);
    expect(find.text('Tap to ask'), findsOneWidget);
    expect(find.bySemanticsLabel('Start recording'), findsOneWidget);
    expect(find.text('No active camera session available.'), findsOneWidget);
    // No developer details on the phone.
    expect(find.textContaining('Session:'), findsNothing);
    expect(find.textContaining('Evidence frames'), findsNothing);
  });

  testWidgets('record action clearly rejects missing camera session', (
    tester,
  ) async {
    await tester.pumpWidget(
      const ProviderScope(child: MaterialApp(home: VoiceQuestionScreen())),
    );
    await tester.tap(find.byKey(const Key('record-button')));
    await tester.pump();
    expect(
      find.text('Start a camera session before asking a question.'),
      findsOneWidget,
    );
    // Nothing was recorded, so there is nothing to send.
    expect(find.text('Send question'), findsNothing);
  });
}
