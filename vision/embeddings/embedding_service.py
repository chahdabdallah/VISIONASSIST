"""Multilingual, versioned semantic embeddings for persisted observations.

This module deliberately has no FastAPI or LiveKit dependency. Model weights
are loaded lazily and locally so enabling semantic indexing cannot cause an
unexpected download while a camera worker is starting.
"""
from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import Any, Callable, Iterable, Sequence
import re
import unicodedata

import numpy as np

from vision.interfaces import EmbeddingService


EMBEDDING_DIMENSION = 384
DEFAULT_MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class EmbeddingUnavailableError(RuntimeError):
    """The configured local embedding checkpoint could not be used."""


class EmbeddingValidationError(ValueError):
    """A model returned a vector that cannot safely be persisted."""


@dataclass(frozen=True)
class EmbeddingModelSpec:
    identifier: str
    revision: str
    dimension: int = EMBEDDING_DIMENSION
    device: str = "cpu"
    local_files_only: bool = True

    def __post_init__(self) -> None:
        if not self.identifier.strip():
            raise ValueError("Embedding model identifier is required")
        if not self.revision.strip():
            raise ValueError("Embedding model revision is required")
        if self.dimension != EMBEDDING_DIMENSION:
            raise ValueError(f"VISIONASSIST embeddings must be {EMBEDDING_DIMENSION}-dimensional")
        if self.device not in {"cpu", "cuda"}:
            raise ValueError("Embedding device must be cpu or cuda")


@dataclass(frozen=True)
class EmbeddingResult:
    vector: np.ndarray
    model: EmbeddingModelSpec
    latency_ms: float


def _value(item: object, name: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def _clean(value: object) -> str:
    """Keep observed Unicode text while normalising presentation-only whitespace."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value)).strip()


def _box_key(item: object) -> tuple[float, float, float, float]:
    box = _value(item, "bounding_box", ())
    try:
        values = tuple(float(value) for value in box)
    except (TypeError, ValueError):
        return (float("inf"),) * 4
    return values if len(values) == 4 else (float("inf"),) * 4


def build_searchable_text(ocr_regions: Iterable[object], objects: Iterable[object]) -> str:
    """Build stable text solely from persisted OCR and object observations."""
    ocr_values = []
    for item in sorted(ocr_regions, key=lambda value: (_box_key(value), _clean(_value(value, "text")))):
        text = _clean(_value(item, "text"))
        if text:
            ocr_values.append(text)

    seen_labels: set[str] = set()
    labels = []
    for item in sorted(objects, key=lambda value: (_clean(_value(value, "label")).casefold(), _box_key(value))):
        label = _clean(_value(item, "label"))
        key = label.casefold()
        if label and key not in seen_labels:
            seen_labels.add(key)
            labels.append(label)

    sections = []
    if ocr_values:
        sections.append("OCR: " + "; ".join(ocr_values))
    if labels:
        sections.append("Objects: " + "; ".join(labels))
    return "\n".join(sections)


class SentenceTransformerEmbeddingService(EmbeddingService):
    """Lazily loaded local Sentence Transformers encoder.

    ``model_loader`` exists for tests and returns an object exposing a
    SentenceTransformer-compatible ``encode`` method.
    """
    def __init__(self, spec: EmbeddingModelSpec, *, model_loader: Callable[[EmbeddingModelSpec], Any] | None = None) -> None:
        self.spec = spec
        self._model_loader = model_loader or self._load_sentence_transformer
        self._model: Any | None = None

    @property
    def model_identity(self) -> str:
        return self.spec.identifier

    @property
    def model_revision(self) -> str:
        return self.spec.revision

    def _load_sentence_transformer(self, spec: EmbeddingModelSpec) -> Any:
        try:
            from sentence_transformers import SentenceTransformer
            return SentenceTransformer(spec.identifier, device=spec.device, revision=spec.revision, local_files_only=spec.local_files_only)
        except Exception as exc:
            source = "local cache" if spec.local_files_only else "configured model source"
            raise EmbeddingUnavailableError(f"Cannot load embedding model {spec.identifier!r} from {source}: {exc}") from exc

    def _get_model(self) -> Any:
        if self._model is None:
            try:
                self._model = self._model_loader(self.spec)
            except EmbeddingUnavailableError:
                raise
            except Exception as exc:
                raise EmbeddingUnavailableError("Embedding model initialization failed") from exc
        return self._model

    def _validate(self, vector: object) -> np.ndarray:
        array = np.asarray(vector, dtype=np.float32)
        if array.ndim != 1 or array.size != self.spec.dimension:
            raise EmbeddingValidationError(f"Expected a {self.spec.dimension}-dimensional embedding, got {array.shape}")
        if not np.isfinite(array).all():
            raise EmbeddingValidationError("Embedding contains non-finite values")
        norm = float(np.linalg.norm(array))
        if norm == 0:
            raise EmbeddingValidationError("Embedding must not have zero magnitude")
        return array / norm

    def encode(self, text: str) -> np.ndarray:
        return self.encode_with_metadata(text).vector

    def encode_with_metadata(self, text: str) -> EmbeddingResult:
        content = _clean(text)
        if not content:
            raise ValueError("Cannot embed empty searchable content")
        started = perf_counter()
        try:
            encoded = self._get_model().encode([content], convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
        except EmbeddingUnavailableError:
            raise
        except Exception as exc:
            raise EmbeddingUnavailableError("Embedding model inference failed") from exc
        vector = self._validate(np.asarray(encoded)[0])
        return EmbeddingResult(vector, self.spec, (perf_counter() - started) * 1000)

    def encode_batch(self, texts: Sequence[str]) -> list[EmbeddingResult | None]:
        cleaned = [_clean(text) for text in texts]
        positions = [index for index, text in enumerate(cleaned) if text]
        results: list[EmbeddingResult | None] = [None] * len(texts)
        if not positions:
            return results
        started = perf_counter()
        try:
            encoded = self._get_model().encode([cleaned[index] for index in positions], convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
        except Exception as exc:
            raise EmbeddingUnavailableError("Embedding batch inference failed") from exc
        elapsed_ms = (perf_counter() - started) * 1000 / len(positions)
        for index, vector in zip(positions, np.asarray(encoded)):
            results[index] = EmbeddingResult(self._validate(vector), self.spec, elapsed_ms)
        return results

    def build_searchable_text(self, ocr_regions: Iterable[object], objects: Iterable[object]) -> str:
        return build_searchable_text(ocr_regions, objects)

    def index_observation(self, repository: Any, session_id: Any, frame_id: Any, ocr_regions: Iterable[object], objects: Iterable[object], *, allow_model_rebuild: bool = False) -> EmbeddingResult | None:
        searchable = self.build_searchable_text(ocr_regions, objects)
        if not searchable:
            return None
        result = self.encode_with_metadata(searchable)
        stored = repository.set_embedding(session_id, frame_id, result.vector, model_name=self.model_identity, model_revision=self.model_revision, expected_dim=self.spec.dimension, allow_model_rebuild=allow_model_rebuild)
        return result if stored else None
