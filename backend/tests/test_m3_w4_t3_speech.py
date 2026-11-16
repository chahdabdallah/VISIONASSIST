import pytest

from backend.scripts.evaluate_speech_accuracy import (
    normalize, edit_distance, evaluate,
)


def sample(language="en", split="held_out"):
    return {
        "case_id": "T52-EN-01",
        "language": language,
        "split": split,
        "audio_reference": "private/recording.wav",
        "reference_text": "What is on the sign",
        "hypothesis_text": "What is on the sign",
        "reference_verified": "yes",
        "recording_permission": "consented",
    }


def test_exact_match():
    result = evaluate([sample()])
    assert result["held_out"]["en"]["wer"] == 0
    assert result["held_out"]["en"]["cer"] == 0


def test_word_substitution():
    row = sample()
    row["hypothesis_text"] = "What is near the sign"
    result = evaluate([row])
    assert result["held_out"]["en"]["word_errors"] == 1
    assert result["held_out"]["en"]["wer"] == 1 / 5


def test_french_unicode_normalization():
    assert normalize("ÉCOLE!") == normalize("école")
    assert edit_distance(
        normalize("École"),
        normalize("ecole"),
    ) == 1


def test_missing_reference_rejected():
    row = sample()
    row["reference_text"] = ""
    with pytest.raises(ValueError):
        evaluate([row])


def test_unverified_reference_rejected():
    row = sample()
    row["reference_verified"] = "no"
    with pytest.raises(ValueError):
        evaluate([row])


def test_empty_hypothesis_counts_as_failure():
    row = sample()
    row["hypothesis_text"] = ""
    result = evaluate([row])
    assert result["held_out"]["en"]["wer"] == 1.0


def test_tuning_not_mixed_with_held_out():
    row = sample(split="tuning")
    result = evaluate([row])
    assert result["tuning"]["en"]["recordings"] == 1
    assert result["held_out"]["en"]["wer"] is None


def test_duplicate_case_rejected():
    row = sample()
    with pytest.raises(ValueError):
        evaluate([row, row])


def test_dataset_language_mismatch_rejected():
    row = sample()
    case = {
        "case_id": row["case_id"],
        "language": "fr",
        "split": "held_out",
    }
    with pytest.raises(ValueError):
        evaluate([row], [case])


def test_missing_results_not_invented():
    row = sample()
    row["reference_text"] = ""
    row["hypothesis_text"] = ""
    result = evaluate([row])
    assert result["held_out"]["en"]["wer"] is None
    assert result["held_out"]["en"]["recordings"] == 0
