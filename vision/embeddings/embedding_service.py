import numpy as np

from vision.interfaces import EmbeddingService
from vision.exceptions import ServiceNotReadyError


class SentenceTransformerEmbeddingService(EmbeddingService):
    def encode(self, text: str) -> np.ndarray:
        raise ServiceNotReadyError(
            "Sentence Transformer inference is not implemented yet."
        )
