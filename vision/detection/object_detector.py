from collections.abc import Sequence

import numpy as np

from vision.interfaces import ObjectDetector
from vision.storage.models import DetectionResult
from vision.exceptions import ServiceNotReadyError


class YOLOXObjectDetector(ObjectDetector):
    def detect(self, image: np.ndarray) -> Sequence[DetectionResult]:
        raise ServiceNotReadyError(
            "YOLOX object detection is not implemented yet."
        )
