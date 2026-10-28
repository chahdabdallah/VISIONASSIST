"""Private local audio storage. Keys are generated internally."""

import os
import re
import uuid
from pathlib import Path


_KEY = re.compile(r"[0-9a-f]{32}\.wav")


class PrivateAudioStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _path(self, key: str) -> Path:
        if not isinstance(key, str) or _KEY.fullmatch(key) is None:
            raise ValueError("Invalid private audio key.")

        path = self.root / key
        if path.is_symlink():
            raise ValueError("Invalid private audio entry.")
        return path

    def save(self, data: bytes) -> str:
        if not isinstance(data, bytes) or not data:
            raise ValueError("Audio bytes are required.")

        key = f"{uuid.uuid4().hex}.wav"
        path = self._path(key)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        flags |= getattr(os, "O_BINARY", 0)
        descriptor = os.open(path, flags, 0o600)

        try:
            with os.fdopen(descriptor, "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
        except BaseException:
            path.unlink(missing_ok=True)
            raise

        return key

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def read_bounded(self, key: str, *, max_bytes: int) -> bytes:
        if max_bytes <= 0:
            raise ValueError("Invalid audio read limit.")
        with self._path(key).open("rb") as source:
            data = source.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("Stored audio exceeds the delivery limit.")
        return data

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def default_audio_root() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise RuntimeError("Private audio storage location is unavailable.")
    return Path(local) / "VISIONASSIST" / "private-audio"
