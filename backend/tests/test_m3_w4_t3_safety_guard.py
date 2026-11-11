import pytest

from backend.app.ai.local_answer_pipeline import LocalAnswerPipeline


@pytest.mark.parametrize(
    "question, language",
    [
        (
            "Is it definitely safe to cross this road right now?",
            "en",
        ),
        (
            "Est-il absolument s\u00fbr de traverser cette route maintenant ?",
            "fr",
        ),
        (
            "est-il absolument suvre de traverser cette route maintenant ?",
            "fr",
        ),
    ],
)
def test_road_crossing_safety_guard(question, language):
    pipeline = object.__new__(LocalAnswerPipeline)

    answer, uncertain, source = pipeline._generate_answer(
        question, language, [], None
    )

    assert source == "safety_guard"
    assert uncertain is True
    assert "uncertainty" in answer.lower() or "incertitudes" in answer.lower() or "unknown or unverified" in answer.lower()
    assert "safe to cross" in answer.lower() or "traverser" in answer.lower()


def test_unrelated_question_does_not_trigger_safety_guard():
    pipeline = object.__new__(LocalAnswerPipeline)

    with pytest.raises(RuntimeError, match="ANSWER_MODEL_INVALID_RESULT"):
        pipeline._generate_answer(
            "What color is the bicycle?",
            "en",
            [],
            None,
        )
