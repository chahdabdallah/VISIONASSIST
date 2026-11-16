import numpy as np
import pytest

from vision.enhancement.image_enhancer import OpenCVImageEnhancer


def test_dim_low_contrast_frame_is_enhanced_without_mutating_source():
    source = np.full((80, 120, 3), 35, dtype=np.uint8)
    original = source.copy()

    enhanced = OpenCVImageEnhancer().enhance(source)

    assert enhanced.shape == source.shape
    assert enhanced.dtype == np.uint8
    assert not np.array_equal(enhanced, source)
    np.testing.assert_array_equal(source, original)


def test_clear_bright_frame_is_left_unchanged():
    source = np.zeros((80, 120, 3), dtype=np.uint8)
    source[:, 60:] = 255

    assert OpenCVImageEnhancer().enhance(source) is source


def test_enhancement_reports_when_and_why_it_changed_the_derivative():
    source = np.full((80, 120, 3), 35, dtype=np.uint8)
    result = OpenCVImageEnhancer().enhance_with_metadata(source)
    assert result.applied is True
    assert result.method == "LAB-CLAHE"
    assert result.image.shape == source.shape
    assert result.image.dtype == source.dtype
    np.testing.assert_array_equal(source, np.full_like(source, 35))


@pytest.mark.parametrize("image", [
    np.array([], dtype=np.uint8),
    np.zeros((20, 20), dtype=np.uint8),
    np.zeros((20, 20, 4), dtype=np.uint8),
    np.zeros((20, 20, 3), dtype=np.float32),
])
def test_invalid_frame_is_rejected(image):
    with pytest.raises(ValueError):
        OpenCVImageEnhancer().enhance(image)
