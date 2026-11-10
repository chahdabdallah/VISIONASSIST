import numpy as np
import pytest
from vision.ocr.ocr_service import PaddleOCRService, normalize_text

class Engine:
    def ocr(self, image, cls=True):
        return [[
            ([[1, 2], [31, 2], [31, 18], [1, 18]], ("Entrée  Principale", .92)),
            ([[4, 30], [20, 30], [20, 45], [4, 45]], ("Room 101", .88)),
        ]]

def test_normalization_preserves_display_accents_and_normalizes_search():
    assert normalize_text("  Entrée   PRINCIPALE ") == "entrée principale"

def test_recognizes_multiple_regions_with_boxes_and_confidence():
    image=np.zeros((64,64,3),dtype=np.uint8)
    items=PaddleOCRService(engine=Engine(), min_confidence=.8).recognize(image)
    assert [x.text for x in items] == ["Entrée  Principale", "Room 101"]
    assert items[0].normalized_text == "entrée principale"
    assert items[0].bounding_box == (1.0,2.0,31.0,18.0)

def test_invalid_image_and_bad_engine_output_are_recoverable():
    with pytest.raises(ValueError): PaddleOCRService(engine=Engine()).recognize(np.zeros((4,4),dtype=np.uint8))
    assert PaddleOCRService(engine=lambda: None).model_identifier
