"""Bounded image input for the trusted local AI smoke helper."""

import io
from pathlib import Path

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_EDGE = 2048
MAX_IMAGE_PIXELS = 2_097_152


def read_demo_image(path: Path) -> bytes:
    # Read once so validation and the model receive identical bytes.
    with path.open("rb") as source:
        data = source.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Input file exceeds the 10 MiB demo limit.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        image_format = "png_pipe"
    elif data.startswith(b"\xff\xd8\xff"):
        image_format = "jpeg_pipe"
    else:
        raise ValueError("Image must be a valid PNG or JPEG.")

    import av

    try:
        with av.open(io.BytesIO(data), format=image_format) as container:
            stream = container.streams.video[0]
            width, height = stream.width, stream.height
            if (
                width <= 0 or height <= 0
                or max(width, height) > MAX_IMAGE_EDGE
                or width * height > MAX_IMAGE_PIXELS
            ):
                raise ValueError(
                    "Image exceeds the demo limit of 2048 pixels per edge "
                    "and 2097152 total pixels, or has invalid dimensions."
                )
            frame = next(container.decode(stream), None)
            if frame is None or (frame.width, frame.height) != (width, height):
                raise ValueError("Image could not be decoded consistently.")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Image decoding failed. Provide a valid PNG or JPEG.") from exc
    return data
