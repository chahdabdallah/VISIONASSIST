from datetime import datetime, timedelta, timezone

import pytest

from backend.app.ai.question_intent import IntentKind, interpret_question


NOW = datetime(2026, 11, 3, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize("text,language,expected", [
    ("What is in front of me?", "en", IntentKind.CURRENT),
    ("What object is that?", "en", IntentKind.CURRENT),
    ("What text do you see?", "en", IntentKind.CURRENT),
    ("What is in a front of me?", "en", IntentKind.CURRENT),
    ("What is written here?", "en", IntentKind.CURRENT),
    ("What do you see right now?", "en", IntentKind.CURRENT),
    ("Que vois-tu devant moi ?", "fr", IntentKind.CURRENT),
    ("Que vois-tu maintenant ?", "fr", IntentKind.CURRENT),
    ("What did the sign just say?", "en", IntentKind.RECENT),
    ("What did the sign I just passed say?", "en", IntentKind.RECENT),
    ("What was written on the door I just passed?", "en", IntentKind.RECENT),
    ("Did we pass next to an exit sign?", "en", IntentKind.HISTORY),
    ("Le panneau que je viens de passer ?", "fr", IntentKind.RECENT),
    ("What was on that door earlier?", "en", IntentKind.HISTORY),
    ("Que disait le panneau auparavant ?", "fr", IntentKind.HISTORY),
    ("Quels objets etaient visibles plus tot ?", "fr", IntentKind.HISTORY),
    ("What is that?", "en", IntentKind.CURRENT),
    ("What was that?", "en", IntentKind.RECENT),
    ("Que dit ce panneau ?", "fr", IntentKind.CURRENT),
    ("Did you see a cup earlier?", "en", IntentKind.HISTORY),
    ("Is there any sign you saw that said exit?", "en", IntentKind.HISTORY),
    ("Have you seen a door?", "en", IntentKind.HISTORY),
    ("As-tu vu un panneau sortie ?", "fr", IntentKind.HISTORY),
    ("What can you see?", "en", IntentKind.CURRENT),
    ("What was in front of me 5 minutes ago?", "en", IntentKind.WINDOW),
    ("Qu'est-ce que tu as vu il y a 2 minutes ?", "fr", IntentKind.WINDOW),
    ("What was on the sign yesterday?", "en", IntentKind.CLARIFY),
    ("What was on the door at 12:30?", "en", IntentKind.CLARIFY),
    ("What is in front of me now compared with earlier?", "en", IntentKind.CLARIFY),
])
def test_intent_cases(text, language, expected):
    result = interpret_question(text, language, NOW)
    assert result.kind == expected
    assert result.transcript == text
    if expected == IntentKind.CLARIFY:
        assert result.clarification


def test_recent_memory_is_bounded_to_fifteen_minutes():
    result = interpret_question("What did the door I just passed say?", "en", NOW)
    assert result.kind == IntentKind.RECENT
    assert result.start == NOW - timedelta(minutes=15)
    assert result.end == NOW


def test_historical_memory_is_bounded_to_retention_window():
    result = interpret_question("What was written on that door earlier?", "en", NOW)
    assert result.kind == IntentKind.HISTORY
    assert result.start == NOW - timedelta(hours=24)
    assert result.end == NOW


@pytest.mark.parametrize("text,language", [
    ("What signs appeared in the last 5 minutes?", "en"),
    ("Les panneaux des dernieres 5 minutes ?", "fr"),
])
def test_explicit_window_is_anchored(text, language):
    result = interpret_question(text, language, NOW)
    assert result.kind == IntentKind.WINDOW
    assert result.start == NOW - timedelta(minutes=5)
    assert result.end == NOW


@pytest.mark.parametrize("text", [
    "Signs in the last 0 minutes",
    "Signs in the last 25 hours",
])
def test_invalid_window_requires_clarification(text):
    assert interpret_question(text, "en", NOW).kind == IntentKind.CLARIFY


def test_original_accents_preserved():
    text = "Quels objets \u00e9taient visibles plus t\u00f4t ?"
    result = interpret_question(text, "fr", NOW)
    assert result.kind == IntentKind.HISTORY
    assert result.transcript == text


def test_naive_anchor_rejected():
    with pytest.raises(ValueError):
        interpret_question("What is in front of me?", "en", datetime(2026, 11, 3))


def test_historical_request_never_becomes_current():
    result = interpret_question("What was on that door earlier?", "en", NOW)
    assert result.kind == IntentKind.HISTORY
    assert result.end == NOW


@pytest.mark.parametrize("question", [
    "Qu'est-ce qu'il y a devant moi ?", "Qu'est-ce qu'il y a sur le tableau ?",
    "Il y a quoi devant moi ?", "Est-ce qu'il y a une porte ?",
])
def test_french_il_y_a_means_there_is_not_a_time(question):
    from datetime import datetime, timezone
    from backend.app.ai.question_intent import IntentKind, interpret_question

    assert interpret_question(question, "fr", datetime.now(timezone.utc)).kind == IntentKind.CURRENT


def test_french_past_tense_with_il_y_avait_searches_memory():
    from datetime import datetime, timezone
    from backend.app.ai.question_intent import IntentKind, interpret_question

    kind = interpret_question("Qu'est-ce qu'il y avait tout à l'heure ?", "fr",
                              datetime.now(timezone.utc)).kind
    assert kind in (IntentKind.RECENT, IntentKind.HISTORY)
    assert interpret_question("Qu'as-tu vu il y a 5 minutes ?", "fr",
                              datetime.now(timezone.utc)).kind == IntentKind.WINDOW
