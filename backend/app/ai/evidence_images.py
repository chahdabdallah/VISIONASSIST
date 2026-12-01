"""Validate supplied image bytes without opening caller-supplied paths."""

import io
import warnings

from PIL import Image


MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000


def valid_image(data, mime_type):
    expected = {"image/jpeg": "JPEG", "image/png": "PNG"}.get(mime_type)
    if (
        expected is None
        or not isinstance(data, bytes)
        or not data
        or len(data) > MAX_IMAGE_BYTES
    ):
        return False

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if (
                    image.format != expected
                    or image.width <= 0
                    or image.height <= 0
                    or image.width * image.height > MAX_IMAGE_PIXELS
                    or getattr(image, "n_frames", 1) != 1
                ):
                    return False
                image.verify()

            with Image.open(io.BytesIO(data)) as image:
                image.load()
        return True
    except Exception:
        return False
