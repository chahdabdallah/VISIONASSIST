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
        ("T52-EN-10", "en", "What is that?"),
        ("T52-FR-10", "fr", "Que dit ce panneau ?"),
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
