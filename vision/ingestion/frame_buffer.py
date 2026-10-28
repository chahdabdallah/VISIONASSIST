import asyncio
from vision.storage.models import FrameCandidate


class FrameBuffer:
    def __init__(self, max_size: int = 30):
        if max_size <= 0:
            raise ValueError("Buffer size must be positive")

        self._queue = asyncio.Queue(maxsize=max_size)
        self._closed = False
        self._close_event = asyncio.Event()
        self.dropped_frames = 0

    async def put(self, frame: FrameCandidate):
        if self._closed:
            raise RuntimeError("Frame buffer is closed")
        if not isinstance(frame, FrameCandidate):
            raise TypeError("Expected a FrameCandidate")
        if self._queue.full():
            self._queue.get_nowait()
            self._queue.task_done()
            self.dropped_frames += 1
        self._queue.put_nowait(frame)

    async def get(self) -> FrameCandidate:
        if not self._queue.empty():
            return self._queue.get_nowait()
        if self._closed:
            raise RuntimeError("Frame buffer is closed")

        frame_task = asyncio.create_task(self._queue.get())
        close_task = asyncio.create_task(self._close_event.wait())
        try:
            done, pending = await asyncio.wait(
                {frame_task, close_task}, return_when=asyncio.FIRST_COMPLETED
            )
            if frame_task in done:
                return frame_task.result()
            raise RuntimeError("Frame buffer is closed")
        finally:
            for task in (frame_task, close_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(frame_task, close_task, return_exceptions=True)

    def task_done(self):
        self._queue.task_done()

    def clear(self):
        removed = 0

        while True:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break

            self._queue.task_done()
            removed += 1

        self.dropped_frames += removed
        return removed

    def close(self):
        self._closed = True
        self._close_event.set()

    @property
    def size(self) -> int:
        return self._queue.qsize()

    @property
    def is_closed(self) -> bool:
        return self._closed
