import importlib

import pytest

from vision.exceptions import ServiceNotReadyError


MODULES = [
    "vision.config.settings",
    "vision.ingestion.frame_buffer",
    "vision.selection.frame_selector",
    "vision.enhancement.image_enhancer",
    "vision.ocr.ocr_service",
    "vision.detection.object_detector",
    "vision.embeddings.embedding_service",
    "vision.retrieval.retrieval_service",
    "vision.storage.models",
    "vision.storage.repository",
]


@pytest.mark.parametrize("module_name", MODULES)
def test_module_imports(module_name):
    module = importlib.import_module(module_name)
    assert module is not None


def test_unimplemented_ocr_fails_explicitly():
    import numpy as np

    from vision.ocr.ocr_service import PaddleOCRService

    service = PaddleOCRService()
    image = np.zeros((20, 20, 3), dtype=np.uint8)

    with pytest.raises(ServiceNotReadyError):
        service.recognize(image)
