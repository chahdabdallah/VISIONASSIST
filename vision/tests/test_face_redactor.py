import numpy as np

from vision.privacy.face_redactor import FaceRedactor


class _FaceCascade:
    def empty(self):
        return False

    def detectMultiScale(self, image, **_kwargs):
        return [(20, 15, 30, 30)]


def test_redactor_pixelates_face_region_without_mutating_input():
    source = np.random.default_rng(17).integers(
        0, 256, (80, 100, 3), dtype=np.uint8,
    )
    original = source.copy()
    result = FaceRedactor(cascades=[_FaceCascade()]).redact(source)

    assert result.faces_redacted == 1
    assert result.image.shape == source.shape
    assert result.image.dtype == np.uint8
    assert np.array_equal(source, original)
    assert not np.array_equal(result.image[6:55, 14:56], original[6:55, 14:56])
    assert np.array_equal(result.image[60:, :], original[60:, :])


def test_redactor_returns_copy_when_no_faces_are_detected():
    class NoFaces(_FaceCascade):
        def detectMultiScale(self, _image, **_kwargs):
            return ()

    source = np.zeros((80, 100, 3), dtype=np.uint8)
    result = FaceRedactor(cascades=[NoFaces()]).redact(source)

    assert result.faces_redacted == 0
    assert result.image is not source
    assert np.array_equal(result.image, source)
