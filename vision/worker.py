import asyncio
import logging
from enum import Enum

from vision.config.settings import VisionSettings, configure_logging
from vision.ingestion.frame_buffer import FrameBuffer

logger = logging.getLogger(__name__)


class WorkerState(str, Enum):
    CREATED = "created"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"


class VisionWorker:
    def __init__(self, settings: VisionSettings):
        self.settings = settings
        self.buffer = FrameBuffer(settings.max_queue_size)
        self.state = WorkerState.CREATED
        self._shutdown_event = asyncio.Event()

    async def start(self):
        if self.state != WorkerState.CREATED:
            raise RuntimeError("Worker can only start once")

        self.state = WorkerState.STARTING
        logger.info("Starting vision worker")

        self.state = WorkerState.RUNNING
        logger.info("Vision worker lifecycle initialized")

    async def stop(self):
        if self.state == WorkerState.STOPPED:
            return

        self.state = WorkerState.STOPPING
        self.buffer.close()
        self._shutdown_event.set()

        self.state = WorkerState.STOPPED
        logger.info("Vision worker stopped")

    async def run(self):
        await self.start()

        try:
            await self._shutdown_event.wait()
        finally:
            await self.stop()


async def main():
    settings = VisionSettings.from_env()
    configure_logging(settings.log_level)

    worker = VisionWorker(settings)

    try:
        await worker.run()
    except asyncio.CancelledError:
        await worker.stop()
        raise


if __name__ == "__main__":
    asyncio.run(main())
