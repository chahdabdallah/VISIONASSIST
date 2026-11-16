"""Size-limited in-memory output for generated speech."""

from io import BytesIO


MAX_AUDIO_BYTES = 10 * 1024 * 1024


class BoundedAudioBuffer(BytesIO):
    def __init__(self, max_bytes: int = MAX_AUDIO_BYTES):
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        super().__init__()
        self.max_bytes = max_bytes

    def write(self, data):
        if max(self.getbuffer().nbytes, self.tell() + len(data)) > self.max_bytes:
            raise RuntimeError("ANSWER_AUDIO_INVALID")
        return super().write(data)

    def truncate(self, size=None):
        target = self.tell() if size is None else size
        if target > self.max_bytes:
            raise RuntimeError("ANSWER_AUDIO_INVALID")
        return super().truncate(size)
