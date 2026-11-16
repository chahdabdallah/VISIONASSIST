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
    expect(find.text('Auto'), findsOneWidget);
    expect(find.text('English'), findsOneWidget);
    expect(find.text('Français'), findsOneWidget);
    expect(find.text('Start Recording'), findsOneWidget);
    expect(find.text('No active camera session available.'), findsOneWidget);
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
  });
}
