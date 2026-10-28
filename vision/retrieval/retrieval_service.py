from collections.abc import Sequence
from uuid import UUID

from vision.interfaces import RetrievalService
from vision.storage.models import FrameRecord
from vision.exceptions import ServiceNotReadyError


class MultimediaRetrievalService(RetrievalService):
    def search(
        self, query: str, session_id: UUID, limit: int = 5
    ) -> Sequence[FrameRecord]:
        raise ServiceNotReadyError(
            "Multimedia retrieval is not implemented yet."
        )
