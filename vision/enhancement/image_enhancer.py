"""Conservative, conditional low-light / low-contrast enhancement."""

import numpy as np

from vision.interfaces import ImageEnhancer


class OpenCVImageEnhancer(ImageEnhancer):
    """Apply luminance-only CLAHE when the source is visibly dim or flat.

    The original selected frame remains the persisted evidence. Callers use
    this derivative only for OCR and object detector input.
    """

    def __init__(self, *, mean_luminance_threshold=105.0, contrast_threshold=48.0):
        self.mean_luminance_threshold = mean_luminance_threshold
        self.contrast_threshold = contrast_threshold

    def enhance(self, image: np.ndarray) -> np.ndarray:
        if not isinstance(image, np.ndarray) or image.size == 0:
            raise ValueError("Image must be a non-empty NumPy array.")
        if image.dtype != np.uint8:
            raise ValueError("Image must use uint8 pixel values.")
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("Image must be a three-channel BGR image.")

        import cv2

        luminance = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)[:, :, 0]
        mean = float(np.mean(luminance))
        low, high = np.percentile(luminance, (10, 90))
        if mean >= self.mean_luminance_threshold and high - low >= self.contrast_threshold:
            return image

        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        lab[:, :, 0] = clahe.apply(lab[:, :, 0])
        return np.ascontiguousarray(cv2.cvtColor(lab, cv2.COLOR_LAB2BGR))
