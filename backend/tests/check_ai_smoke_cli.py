"""Local smoke-helper checks. Run with the pinned AI environment on Windows."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave


class AISmokeCLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.image = self.folder / "fixture.png"
        from backend.tests.check_ai_inputs import png
        self.image.write_bytes(png(1, 1))
        self.audio = self.folder / "silence.wav"
        with wave.open(str(self.audio), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\x00\x00" * 3 * 16000)

    def run_demo(self, audio=None, image=None, language="en"):
        return subprocess.run(
            [
                sys.executable, "-m", "backend.scripts.ai_smoke_demo",
                "--language", language,
                "--audio", str(audio or self.audio),
                "--image", str(image or self.image),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )

    def assert_stopped(self, result, message):
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, output)
        self.assertNotIn("Waiting for image answer...", output)
        self.assertNotIn("Generated audio:", output)

    def test_missing_audio(self):
        result = self.run_demo(audio=self.folder / "missing.wav")
        self.assert_stopped(result, "Input file not found")

    def test_missing_image(self):
        result = self.run_demo(image=self.folder / "missing.png")
        self.assert_stopped(result, "Input file not found")

    def test_corrupt_image_stops_before_inference(self):
        self.image.write_bytes(b"Not an image")
        result = self.run_demo()
        self.assert_stopped(result, "valid PNG or JPEG")
        self.assertNotIn("Traceback", result.stderr)

    def test_corrupt_audio(self):
        corrupt = self.folder / "corrupt.wav"
        corrupt.write_bytes(b"Not audio")
        result = self.run_demo(audio=corrupt)
        self.assert_stopped(result, "Audio decoding failed")
        self.assertNotIn("Traceback", result.stderr)

    def test_oversized_files(self):
        oversized = self.folder / "oversized.bin"
        with oversized.open("wb") as output:
            output.truncate(10 * 1024 * 1024 + 1)

        for kind in ("audio", "image"):
            with self.subTest(kind=kind):
                arguments = {kind: oversized}
                result = self.run_demo(**arguments)
                self.assert_stopped(result, "10 MiB demo limit")

    def test_audio_duration_limit(self):
        long_audio = self.folder / "long.wav"
        with wave.open(str(long_audio), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\\x00\\x00" * 31 * 16000)

        result = self.run_demo(audio=long_audio)
        self.assert_stopped(result, "30-second demo limit")

    def test_silence_both_languages(self):
        for language in ("en", "fr"):
            with self.subTest(language=language):
                result = self.run_demo(language=language)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("NO_SPEECH:", result.stdout)
                self.assertNotIn("Waiting for image answer...", result.stdout)

    @unittest.skipUnless(os.name == "nt", "Windows locking implementation")
    def test_concurrent_run_is_rejected_and_lock_released(self):
        import msvcrt

        lock_path = Path(tempfile.gettempdir()) / "visionassist-ai-smoke.lock"
        with lock_path.open("a+b") as lock:
            lock.seek(0, 2)
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                result = self.run_demo()
                self.assert_stopped(result, "Another AI smoke demo is running")
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

        result = self.run_demo()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("NO_SPEECH:", result.stdout)


if __name__ == "__main__":
    unittest.main()
