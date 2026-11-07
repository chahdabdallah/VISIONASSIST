"""Run with the pinned AI environment; no models or external services needed."""

import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from backend.scripts.ai_inputs import MAX_IMAGE_BYTES, read_demo_image


def png(width, height):
    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload)))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\0" + b"\xff" * width * 3) * height))
        + chunk(b"IEND", b"")
    )


class AIImageInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "image.png"

    def test_image_bytes_are_preserved(self):
        original = png(1000, 240)
        self.path.write_bytes(original)
        self.assertEqual(read_demo_image(self.path), original)

    def assert_dimension_limit(self, width, height):
        self.path.write_bytes(png(width, height))
        with self.assertRaisesRegex(ValueError, "demo limit"):
            read_demo_image(self.path)

    def test_width_limit(self):
        self.assert_dimension_limit(2049, 1)

    def test_height_limit(self):
        self.assert_dimension_limit(1, 2049)

    def test_total_pixel_limit(self):
        self.assert_dimension_limit(2048, 1025)

    def test_corrupt_images_are_rejected(self):
        for data in (b"not an image", b"\xff\xd8\xff\x00"):
            with self.subTest(data=data):
                self.path.write_bytes(data)
                with self.assertRaises(ValueError):
                    read_demo_image(self.path)

    def test_image_size_limit(self):
        with self.path.open("wb") as output:
            output.truncate(MAX_IMAGE_BYTES + 1)
        with self.assertRaisesRegex(ValueError, "10 MiB"):
            read_demo_image(self.path)

    def test_jpeg_is_accepted(self):
        import io
        import av

        encoded = io.BytesIO()
        with av.open(encoded, mode="w", format="image2pipe") as output:
            stream = output.add_stream("mjpeg", rate=1)
            stream.width = stream.height = 16
            stream.pix_fmt = "yuvj420p"
            frame = av.VideoFrame(16, 16, "yuvj420p")
            for plane in frame.planes:
                plane.update(bytes(plane.buffer_size))
            for packet in stream.encode(frame):
                output.mux(packet)
            for packet in stream.encode():
                output.mux(packet)
        data = encoded.getvalue()
        self.path.write_bytes(data)
        self.assertEqual(read_demo_image(self.path), data)

    def test_boundary_dimensions(self):
        self.path.write_bytes(png(2048, 1024))
        self.assertTrue(read_demo_image(self.path))
