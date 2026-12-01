import importlib

import pytest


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


def test_implemented_ocr_uses_injected_engine_without_loading_models():
    import numpy as np

    from vision.ocr.ocr_service import PaddleOCRService

    class Engine:
        def predict(self, image):
            assert image.shape == (20, 20, 3)
            return [[[
                [[1, 2], [10, 2], [10, 8], [1, 8]],
                ("ENTRÉE", 0.98),
            ]]]

    service = PaddleOCRService(engine=Engine())
    image = np.zeros((20, 20, 3), dtype=np.uint8)

    results = service.recognize(image)

    assert len(results) == 1
    assert results[0].text == "ENTRÉE"
    assert results[0].normalized_text == "entrée"
