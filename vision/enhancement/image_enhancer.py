import numpy as np

from vision.interfaces import ImageEnhancer
from vision.exceptions import ServiceNotReadyError


class OpenCVImageEnhancer(ImageEnhancer):
    def enhance(self, image: np.ndarray) -> np.ndarray:
        raise ServiceNotReadyError(
            "Image enhancement is not implemented yet."
        )
