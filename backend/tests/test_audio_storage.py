import tempfile
import unittest
from pathlib import Path

from backend.app.services.audio_storage import PrivateAudioStore


class PrivateAudioStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "audio"
        self.store = PrivateAudioStore(self.root)

    def test_save_read_delete(self):
        data = b"synthetic-test-audio"
        key = self.store.save(data)

        self.assertRegex(key, r"^[0-9a-f]{32}\.wav$")
        self.assertEqual(self.store.read(key), data)

        self.store.delete(key)
        self.assertFalse((self.root / key).exists())

    def test_identical_content_has_unique_keys(self):
        first = self.store.save(b"same-content")
        second = self.store.save(b"same-content")

        self.assertNotEqual(first, second)
        self.assertEqual(self.store.read(first), self.store.read(second))

    def test_delete_is_repeatable(self):
        key = self.store.save(b"test")
        self.store.delete(key)
        self.store.delete(key)

    def test_invalid_keys_rejected(self):
        keys = (
            "../private.wav",
            r"..\private.wav",
            "/tmp/private.wav",
            r"C:\private.wav",
            "sample.wav",
            "a" * 32 + ".wav/extra",
            "",
            None,
        )
        for key in keys:
            for method in (self.store.read, self.store.delete):
                with self.subTest(key=key, method=method.__name__):
                    with self.assertRaises(ValueError):
                        method(key)

    def test_invalid_content_creates_no_files(self):
        for data in (b"", "not-bytes", None):
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    self.store.save(data)

        self.assertEqual(list(self.root.iterdir()), [])

    def test_missing_file_read_fails(self):
        with self.assertRaises(FileNotFoundError):
            self.store.read("a" * 32 + ".wav")

    def test_separate_roots_are_isolated(self):
        other = PrivateAudioStore(Path(self.temporary.name) / "other")
        key = self.store.save(b"private-test")

        with self.assertRaises(FileNotFoundError):
            other.read(key)

    def test_filename_does_not_contain_content(self):
        key = self.store.save(b"private-recording-name")
        self.assertNotIn("private", key)
        self.assertNotIn("recording", key)
