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


def test_redactor_is_safe_to_share_between_threads():
    """The save thread and the refinement thread share one redactor."""
    import threading

    import numpy as np

    from vision.privacy.face_redactor import FaceRedactor

    redactor = FaceRedactor()
    image = np.random.default_rng(0).integers(0, 255, (1280, 720, 3), dtype=np.uint8)
    errors = []

    def run():
        try:
            for _ in range(5):
                redactor.redact(image)
        except Exception as exc:          # pragma: no cover - the failure case
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
