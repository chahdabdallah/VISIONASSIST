import copy

import pytest

from backend.scripts.evaluate_grounded_answers import evaluate


def sample():
    case = {
        "case_id": "T52-EN-01",
        "split": "held_out",
        "language": "en",
        "scenario": "live_object",
        "temporal_intent": "current",
        "question_text": "What is visible?",
        "allowed_answer": "A cup.",
        "label_source": "verified synthetic fixture",
        "media_permission": "synthetic",
        "frame_reference": "fixture.png",
    }
    score = {
        "case_id": "T52-EN-01",
        "answer_text": "A cup.",
        "evidence_checked": "yes",
        "pixel_verified": "yes",
        "label": "supported_fact",
        "hallucinated_claim": "no",
        "uncertainty_appropriate": "yes",
        "historical_correct": "",
        "reviewer": "reviewer_a",
        "independent_reviewer": "",
    }
    return case, score


def test_supported_answer():
    case, score = sample()
    result = evaluate([case], [score])
    assert result["held_out"]["grounded_correct"] == 1
    assert result["held_out"]["hallucination_cases"] == 0


def test_hallucination_counted():
    case, score = sample()
    score["answer_text"] = "A cup at Montreal Station."
    score["label"] = "hallucinated_fact"
    score["hallucinated_claim"] = "yes"
    result = evaluate([case], [score])
    assert result["held_out"]["hallucination_cases"] == 1
    assert result["held_out"]["grounded_correct"] == 0


def test_unverified_pixels_rejected():
    case, score = sample()
    score["pixel_verified"] = "not_applicable"
    with pytest.raises(ValueError):
        evaluate([case], [score])


def test_missing_label_provenance_rejected():
    case, score = sample()
    case["label_source"] = ""
    with pytest.raises(ValueError):
        evaluate([case], [score])


def test_ambiguous_requires_independent_reviewer():
    case, score = sample()
    case["scenario"] = "ambiguous_question"
    with pytest.raises(ValueError):
        evaluate([case], [score])

    score["independent_reviewer"] = "reviewer_b"
    assert evaluate([case], [score])["reviewed_cases"] == 1


def test_historical_correctness():
    case, score = sample()
    case["temporal_intent"] = "historical"
    score["historical_correct"] = "yes"
    result = evaluate([case], [score])
    assert result["held_out"]["historical_accuracy"] == 1.0


def test_tuning_excluded_from_held_out():
    case, score = sample()
    case["split"] = "tuning"
    result = evaluate([case], [score])
    assert result["tuning"]["reviewed"] == 1
    assert result["held_out"]["reviewed"] == 0


def test_unscored_case_is_not_measured():
    case, score = sample()
    score = {key: "" for key in score}
    score["case_id"] = case["case_id"]
    result = evaluate([case], [score])
    assert result["pending_cases"] == 1
    assert result["held_out"]["metrics"] is None


def test_duplicate_scoring_rejected():
    case, score = sample()
    with pytest.raises(ValueError):
        evaluate([case], [score, copy.deepcopy(score)])

def test_supported_fact_cannot_contain_hallucination():
    case, score = sample()
    score["hallucinated_claim"] = "yes"
    with pytest.raises(ValueError, match="unsupported success label"):
        evaluate([case], [score])


def test_correct_abstention_requires_appropriate_uncertainty():
    case, score = sample()
    score["label"] = "correct_abstention"
    score["uncertainty_appropriate"] = "no"
    with pytest.raises(ValueError, match="abstention not appropriate"):
        evaluate([case], [score])


def test_inappropriate_certainty_is_not_marked_appropriate():
    case, score = sample()
    score["label"] = "inappropriate_certainty"
    score["uncertainty_appropriate"] = "yes"
    with pytest.raises(ValueError, match="certainty label inconsistent"):
        evaluate([case], [score])


def test_correct_abstention_counts_as_grounded():
    case, score = sample()
    case["scenario"] = "no_relevant_evidence"
    score["answer_text"] = "I cannot determine that from the evidence."
    score["label"] = "correct_abstention"

    result = evaluate([case], [score])
    assert result["held_out"]["grounded_correct"] == 1
    assert result["held_out"]["hallucination_cases"] == 0
