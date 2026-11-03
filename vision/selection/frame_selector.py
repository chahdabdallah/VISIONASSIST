
from vision.interfaces import FrameSelector
from vision.storage.models import FrameCandidate, SelectedFrame
from vision.exceptions import ServiceNotReadyError


class QualityFrameSelector(FrameSelector):
    def select(self, frame: FrameCandidate) -> SelectedFrame | None:
        raise ServiceNotReadyError(
            "Frame selection is not implemented yet."
        )
