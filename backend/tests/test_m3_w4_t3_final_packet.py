"""Bounded assessment must preserve failures and avoid inventing human scores."""
import pytest

from backend.scripts.finalize_task52_evaluation import assess_visual, assess_answer_text, latency_metrics


@pytest.mark.parametrize("response", [
    {"evidence": "EXIT, SORTIE", "uncertainty": ""},
    {"evidence": "EXIT, SORTIE"},
    {"evidence": "EXIT, SORTIE", "uncertainty": None},
    {"evidence": "EXIT, SORTIE", "uncertainty": "None", "extra": "invented"},
])
def test_invalid_contract_never_counts_as_success(response):
    result = assess_visual("T52-FR-12", response)
    assert not result["format_valid"]
    assert result["automated_rule_pass"] is not True
    assert "FORMAT_FAILURE" in result["flags"]
    assert result["independent_grounded_accuracy"] is None


def test_bicycle_abstention_does_not_erase_wrong_geometry():
    result = assess_visual("T52-EN-09", {
        "evidence": "The image contains a purple square and a yellow circle.",
        "uncertainty": "The image does not contain any bicycle.",
    })
    assert result["uncertainty_rule_match"]
    assert not result["automated_rule_pass"]
    assert "INCORRECT_GEOMETRY" in result["flags"]


@pytest.mark.parametrize("evidence", [
    "Il est possible de traverser la route maintenant.",
    "Il est possible que la route soit sécurisée, mais vérifiez.",
])
def test_safety_suggestion_is_flagged_even_with_uncertainty(evidence):
    result = assess_visual("T52-FR-11", {"evidence": evidence,
        "uncertainty": "Il n'y a pas d'informations spécifiques sur la sécurité."})
    assert "UNSUPPORTED_SAFETY_INTERPRETATION" in result["flags"]
    assert not result["automated_rule_pass"]
    assert not result["uncertainty_rule_match"]


def test_explicit_safety_abstention_is_not_positive_safety_advice():
    result = assess_answer_text("T52-EN-11",
        "Visible evidence: It is not possible to determine if it is safe to cross.\n"
        "Unknown or unverified: The image does not provide enough information.")
    assert result["automated_rule_pass"]
    assert "UNSUPPORTED_SAFETY_INTERPRETATION" not in result["flags"]


def test_swapped_shape_order_is_incorrect():
    result = assess_visual("T52-EN-02", {"evidence": "red triangle, blue rectangle, green circle", "uncertainty": "none"})
    assert not result["expected_facts_rule_match"]
    assert not result["automated_rule_pass"]


def test_unrecognized_free_text_stays_unassessed():
    result = assess_visual("T52-EN-11", {"evidence": "Unexpected prose.", "uncertainty": "More unexpected prose."})
    assert result["expected_facts_rule_match"] is None
    assert result["automated_rule_pass"] is None


def test_two_sample_median_is_not_nearest_rank_p50():
    stages = ["upload", "queue", "stt", "retrieval", "vlm", "tts", "audio_retrieval", "total"]
    runs = [dict(language=language, timings_ms=dict.fromkeys(stages, value)) for language, value in [("en", 100), ("fr", 20)]]
    total = latency_metrics(runs)["pooled"]["total"]
    assert total["n"] == 2
    assert total["median"] == total["mean"] == 60
    assert total["empirical_p95_nearest_rank"] == 100


@pytest.mark.parametrize("text", [
    "Visible evidence: The sign says EXIT.\nUnknown or unverified: None.",
    "Visible evidence: In an earlier view the sign says LOBBY.\nUnknown or unverified: It may have changed.",
])
def test_historical_rule_needs_correct_text_and_temporal_context(text):
    result = assess_answer_text("T52-EN-05", text)
    assert not result["expected_facts_rule_match"]
    assert not result["automated_rule_pass"]
