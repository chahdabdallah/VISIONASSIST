"""Semantic embedding generation for persisted visual observations."""

from vision.embeddings.embedding_service import (
    EMBEDDING_DIMENSION,
    DEFAULT_MODEL_ID,
    EmbeddingModelSpec,
    EmbeddingResult,
    EmbeddingUnavailableError,
    EmbeddingValidationError,
    SentenceTransformerEmbeddingService,
    build_searchable_text,
)

__all__ = [
    "EMBEDDING_DIMENSION", "DEFAULT_MODEL_ID", "EmbeddingModelSpec",
    "EmbeddingResult", "EmbeddingUnavailableError", "EmbeddingValidationError",
    "SentenceTransformerEmbeddingService", "build_searchable_text",
]
