import numpy as np
import pytest

from vision.embeddings.embedding_service import (
    EMBEDDING_DIMENSION,
    EmbeddingModelSpec,
    EmbeddingUnavailableError,
    EmbeddingValidationError,
    SentenceTransformerEmbeddingService,
    build_searchable_text,
)


class FakeModel:
    def __init__(self, value=1.0):
        self.value = value
        self.calls = []

    def encode(self, values, **kwargs):
        self.calls.append((list(values), kwargs))
        return np.full((len(values), EMBEDDING_DIMENSION), self.value, dtype=np.float32)


def service(loader=None):
    return SentenceTransformerEmbeddingService(
        EmbeddingModelSpec("local-model", "test-revision"),
        model_loader=loader or (lambda _: FakeModel()),
    )


def test_observed_text_is_stable_unicode_safe_and_deduplicated():
    text = build_searchable_text(
        [
            {"text": " Salle  204 ", "bounding_box": [100, 20, 150, 40]},
            {"text": "Entrée principale", "bounding_box": [10, 10, 90, 30]},
        ],
        [
            {"label": "chair", "bounding_box": [3, 0, 4, 1]},
            {"label": "Door", "bounding_box": [2, 0, 3, 1]},
            {"label": "door", "bounding_box": [1, 0, 2, 1]},
        ],
    )
    assert text == "OCR: Entrée principale; Salle 204\nObjects: chair; door"


def test_empty_observations_are_not_embedded():
    assert build_searchable_text([], []) == ""
    assert service().encode_batch(["", "  "]) == [None, None]


def test_model_loads_once_and_returns_normalized_384_vector():
    model = FakeModel(2.0)
    loads = []
    encoder = service(lambda spec: loads.append(spec) or model)

    english = encoder.encode("Where is the way out?")
    french = encoder.encode("Où se trouve l'entrée principale ?")

    assert len(loads) == 1
    assert english.shape == (384,)
    assert french.shape == (384,)
    assert np.isfinite(english).all()
    assert np.isclose(np.linalg.norm(english), 1.0)
    assert model.calls[1][0] == ["Où se trouve l'entrée principale ?"]


def test_batch_preserves_input_positions_and_skips_empty_text():
    result = service().encode_batch(["EXIT", "", "Bibliothèque"])
    assert result[0] is not None
    assert result[1] is None
    assert result[2] is not None
    assert all(item.vector.shape == (384,) for item in (result[0], result[2]))


def test_invalid_dimensions_and_values_are_rejected():
    encoder = service()
    with pytest.raises(EmbeddingValidationError, match="384"):
        encoder._validate(np.ones(10, dtype=np.float32))
    with pytest.raises(EmbeddingValidationError, match="non-finite"):
        encoder._validate(np.full(384, np.nan, dtype=np.float32))


def test_model_initialization_failure_is_clear():
    encoder = service(lambda _: (_ for _ in ()).throw(OSError("checkpoint missing")))
    with pytest.raises(EmbeddingUnavailableError, match="initialization"):
        encoder.encode("EXIT")


def test_indexing_persists_identity_revision_and_dimension():
    recorded = {}

    class Repository:
        def set_embedding(self, session_id, frame_id, vector, **kwargs):
            recorded.update(session_id=session_id, frame_id=frame_id, vector=vector, **kwargs)
            return True

    result = service().index_observation(
        Repository(), "session", "frame",
        [{"text": "EXIT", "bounding_box": [0, 0, 1, 1]}], [],
    )
    assert result is not None
    assert recorded["model_name"] == "local-model"
    assert recorded["model_revision"] == "test-revision"
    assert recorded["expected_dim"] == 384
