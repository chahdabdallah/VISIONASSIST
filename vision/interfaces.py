from uuid import UUID
from abc import ABC, abstractmethod
from collections.abc import Sequence

import numpy as np

from vision.storage.models import (
    FrameCandidate,
    SelectedFrame,
    OCRResult,
    DetectionResult,
    FrameRecord,
)


class FrameSelector(ABC):
    @abstractmethod
    def select(self, frame: FrameCandidate) -> SelectedFrame | None:
        pass


class ImageEnhancer(ABC):
    @abstractmethod
    def enhance(self, image: np.ndarray) -> np.ndarray:
        pass


class OCRService(ABC):
    @abstractmethod
    def recognize(self, image: np.ndarray) -> Sequence[OCRResult]:
        pass


class ObjectDetector(ABC):
    @abstractmethod
    def detect(self, image: np.ndarray) -> Sequence[DetectionResult]:
        pass


class EmbeddingService(ABC):
    @abstractmethod
    def encode(self, text: str) -> np.ndarray:
        pass


class FrameRepository(ABC):
    @abstractmethod
    def save(self, frame: FrameRecord) -> None:
        pass

    @abstractmethod
    def get_by_session(self, session_id: UUID) -> Sequence[FrameRecord]:
        pass


class RetrievalService(ABC):
    @abstractmethod
    def search(
        self, query: str, session_id: UUID, limit: int = 5
    ) -> Sequence[FrameRecord]:
        pass
