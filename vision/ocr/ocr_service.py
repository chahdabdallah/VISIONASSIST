from collections.abc import Sequence

import numpy as np

from vision.interfaces import OCRService
from vision.storage.models import OCRResult
from vision.exceptions import ServiceNotReadyError


class PaddleOCRService(OCRService):
    def recognize(self, image: np.ndarray) -> Sequence[OCRResult]:
        raise ServiceNotReadyError(
            "PaddleOCR inference is not implemented yet."
        )
