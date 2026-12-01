from pathlib import Path

import numpy as np
from PIL import Image


FIXTURES = Path(__file__).resolve().parents[2] / "test-data" / "vision"
NAMES = (
    "english_sign", "french_sign", "common_objects", "sharp_scene",
    "blurry_scene", "dark_scene", "repeated_scene", "different_scene", "text_free",
)


def test_synthetic_fixtures_load_and_have_valid_shapes():
    for name in NAMES:
        path = FIXTURES / (name + ".png")
        assert path.is_file(), f"Missing fixture: {path}"
        with Image.open(path) as image:
            pixels = np.asarray(image.convert("RGB"))
        assert pixels.ndim == 3 and pixels.shape[2] == 3
        assert pixels.dtype == np.uint8 and pixels.size > 0


def test_repeated_and_different_scene_fixtures():
    def pixels(name):
        with Image.open(FIXTURES / (name + ".png")) as image:
            return np.asarray(image.convert("RGB"))
    assert np.array_equal(pixels("sharp_scene"), pixels("repeated_scene"))
    assert not np.array_equal(pixels("sharp_scene"), pixels("different_scene"))
