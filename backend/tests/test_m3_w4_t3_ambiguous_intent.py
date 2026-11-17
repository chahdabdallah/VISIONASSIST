from datetime import datetime, timezone

import pytest

from backend.app.ai.question_intent import (
    IntentKind,
    interpret_question,
)

NOW = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "case_id,language,question",
    [
        # In a live camera session "What is that?" / "Que dit ce panneau ?"
        # refer to the current view and are answered from it. Genuinely
        # ambiguous time references still require clarification.
        ("T52-EN-10", "en", "What is in front of me now compared with earlier?"),
        ("T52-FR-10", "fr", "Qu'est-ce qu'il y avait hier ?"),
    ],
)
def test_ambiguous_question_requires_clarification(
    case_id, language, question
):
    intent = interpret_question(question, language, NOW)

    assert intent.kind == IntentKind.CLARIFY
    assert intent.clarification
    assert intent.transcript == question

    print(f"{case_id}: PASS - Clarification required")
