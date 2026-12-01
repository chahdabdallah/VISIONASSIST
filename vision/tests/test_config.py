import pytest

from vision.config.settings import (
    VisionSettings,
    ConfigurationError,
)


@pytest.fixture
def valid_environment(monkeypatch):
    monkeypatch.setenv(
        "VISION_DATABASE_URL",
        "postgresql+psycopg://test:test@localhost:5432/testdb",
    )
    monkeypatch.setenv(
        "VISION_LIVEKIT_URL",
        "ws://localhost:7880",
    )
    monkeypatch.setenv("VISION_WORKER_IDENTITY", "test-worker")
    monkeypatch.setenv("VISION_INFERENCE_DEVICE", "cpu")
    monkeypatch.setenv("VISION_LOG_LEVEL", "INFO")
    monkeypatch.setenv("VISION_MAX_QUEUE_SIZE", "30")
    monkeypatch.setenv("VISION_SAMPLING_FPS", "1.0")
    monkeypatch.setenv("VISION_DETECTION_CONFIDENCE", "0.4")
    monkeypatch.setenv("VISION_OCR_LANGUAGES", "en,fr")

    return monkeypatch


def test_configuration_loads(valid_environment):
    settings = VisionSettings.from_env()

    assert settings.worker_identity == "test-worker"
    assert settings.max_queue_size == 30
    assert settings.inference_device == "cpu"
    assert settings.selection_min_sharpness == 40.0
    assert settings.selection_min_novelty == 0.06
    assert settings.selection_min_information == 0.15
    assert settings.image_storage_directory.is_absolute()
    assert settings.image_storage_directory.name == "frames"
    assert settings.embedding_enabled is False
    assert settings.embedding_local_files_only is True


def test_missing_database_url(valid_environment):
    valid_environment.delenv("VISION_DATABASE_URL")

    with pytest.raises(ConfigurationError, match="VISION_DATABASE_URL"):
        VisionSettings.from_env()


def test_missing_livekit_url(valid_environment):
    valid_environment.delenv("VISION_LIVEKIT_URL")

    with pytest.raises(ConfigurationError, match="VISION_LIVEKIT_URL"):
        VisionSettings.from_env()


def test_invalid_database_url(valid_environment):
    valid_environment.setenv("VISION_DATABASE_URL", "not-a-database-url")

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


def test_invalid_queue_size(valid_environment):
    valid_environment.setenv("VISION_MAX_QUEUE_SIZE", "-5")

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


def test_invalid_sampling_rate(valid_environment):
    valid_environment.setenv("VISION_SAMPLING_FPS", "0")

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


def test_invalid_detection_confidence(valid_environment):
    valid_environment.setenv("VISION_DETECTION_CONFIDENCE", "1.5")

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


def test_open_vocabulary_detection_configuration(valid_environment):
    valid_environment.setenv("VISION_DETECTION_BACKEND", "hybrid")
    valid_environment.setenv("VISION_OPEN_VOCABULARY_CLASSES", "door, stairs, elevator")

    settings = VisionSettings.from_env()

    assert settings.detection_backend == "hybrid"
    assert settings.open_vocabulary_classes == ("door", "stairs", "elevator")


@pytest.mark.parametrize("value", ("unknown", "", "yolo-world"))
def test_invalid_detection_backend_is_rejected(valid_environment, value):
    valid_environment.setenv("VISION_DETECTION_BACKEND", value)

    with pytest.raises(ConfigurationError, match="VISION_DETECTION_BACKEND"):
        VisionSettings.from_env()


def test_duplicate_open_vocabulary_classes_are_rejected(valid_environment):
    valid_environment.setenv("VISION_OPEN_VOCABULARY_CLASSES", "door,Door")

    with pytest.raises(ConfigurationError, match="must not contain duplicates"):
        VisionSettings.from_env()


def test_invalid_inference_device(valid_environment):
    valid_environment.setenv("VISION_INFERENCE_DEVICE", "unknown")

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


def test_invalid_ocr_language(valid_environment):
    valid_environment.setenv("VISION_OCR_LANGUAGES", "de")

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


def test_invalid_log_level(valid_environment):
    valid_environment.setenv("VISION_LOG_LEVEL", "INVALID")

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


def test_enabled_embeddings_require_frozen_revision(valid_environment):
    valid_environment.setenv("VISION_EMBEDDING_ENABLED", "true")

    with pytest.raises(ConfigurationError, match="MODEL_REVISION"):
        VisionSettings.from_env()


def test_embedding_configuration_uses_local_cache_by_default(valid_environment):
    valid_environment.setenv("VISION_EMBEDDING_ENABLED", "true")
    valid_environment.setenv("VISION_EMBEDDING_MODEL_REVISION", "pinned-test-revision")

    settings = VisionSettings.from_env()

    assert settings.embedding_enabled is True
    assert settings.embedding_model_revision == "pinned-test-revision"
    assert settings.embedding_local_files_only is True


def test_missing_worker_identity(valid_environment):
    valid_environment.delenv("VISION_WORKER_IDENTITY")

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


def test_invalid_database_port(valid_environment):
    valid_environment.setenv(
        "VISION_DATABASE_URL",
        "postgresql://user:pass@localhost:invalid/db",
    )

    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()


@pytest.mark.parametrize(
    "name,value",
    [
        ("VISION_SELECTION_MIN_SHARPNESS", "-1"),
        ("VISION_SELECTION_MIN_NOVELTY", "1.1"),
        ("VISION_SELECTION_MIN_INFORMATION", "1.1"),
    ],
)
def test_invalid_selection_thresholds(valid_environment, name, value):
    valid_environment.setenv(name, value)
    with pytest.raises(ConfigurationError):
        VisionSettings.from_env()
