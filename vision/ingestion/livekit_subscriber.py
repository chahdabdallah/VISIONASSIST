import logging
from uuid import UUID

from vision.ingestion.frame_buffer import FrameBuffer
from vision.exceptions import ServiceNotReadyError

logger = logging.getLogger(__name__)


class LiveKitSubscriber:
    def __init__(
        self,
        session_id: UUID,
        buffer: FrameBuffer,
        server_url: str,
        participant_identity: str,
    ):
        if not isinstance(session_id, UUID):
            raise TypeError("session_id must be a UUID")
        if not isinstance(buffer, FrameBuffer):
            raise TypeError("buffer must be a FrameBuffer")
        if not server_url:
            raise ValueError("LiveKit server URL is required")
        if not participant_identity:
            raise ValueError("Participant identity is required")

        self.session_id = session_id
        self.buffer = buffer
        self.server_url = server_url
        self.participant_identity = participant_identity
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self, token: str):
        if not token:
            raise ValueError("LiveKit access token is required")

        raise ServiceNotReadyError(
            "LiveKit connection requires integration with "
            "Member 1's stream and Member 3's token service."
        )

    async def disconnect(self):
        self._connected = False
        logger.info("LiveKit subscriber disconnected")
