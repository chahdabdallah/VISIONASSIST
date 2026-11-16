import 'package:flutter_test/flutter_test.dart';
import 'package:visionassist/models/question_answer.dart';

void main() {
  test('parses a completed evidence-grounded answer', () {
    final result = QuestionResult.fromJson({
      'question_id': 'question-1',
      'session_id': 'session-1',
      'status': 'completed',
      'language': 'fr',
      'transcript': 'Qu est ce que le panneau dit',
      'answer_text': 'Le panneau indique entree.',
      'uncertain': false,
      'evidence_frame_ids': ['frame-1', 'frame-2'],
      'audio_url': '/api/v1/questions/question-1/audio',
      'error': null,
    });

    expect(result.questionId, 'question-1');
    expect(result.sessionId, 'session-1');
    expect(result.language, 'fr');
    expect(result.answerText, 'Le panneau indique entree.');
    expect(result.evidenceFrameIds, ['frame-1', 'frame-2']);
    expect(result.isCompleted, isTrue);
    expect(result.isUncertain, isFalse);
  });

  test('preserves backend uncertainty without inventing an answer', () {
    final result = QuestionResult.fromJson({
      'question_id': 'question-2',
      'session_id': 'session-2',
      'status': 'completed',
      'language': 'en',
      'transcript': 'What does the sign say',
      'answer_text':
          'I cannot read the sign clearly from the available evidence.',
      'uncertain': true,
      'evidence_frame_ids': const [],
      'audio_url': null,
      'error': null,
    });

    expect(result.isCompleted, isTrue);
    expect(result.isUncertain, isTrue);
    expect(result.evidenceFrameIds, isEmpty);
  });

  test('recognizes backend terminal processing failures', () {
    final result = QuestionResult.fromJson({
      'question_id': 'question-3',
      'session_id': 'session-3',
      'status': 'failed',
      'language': 'en',
      'transcript': null,
      'answer_text': null,
      'uncertain': null,
      'evidence_frame_ids': const [],
      'audio_url': null,
      'error': {
        'code': 'EVIDENCE_UNAVAILABLE',
        'message': 'No suitable visual evidence is available.',
      },
    });

    expect(result.isTerminalFailure, isTrue);
    expect(result.errorMessage, 'No suitable visual evidence is available.');
  });
}
