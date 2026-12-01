import os
import logging
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


class ConfigurationError(ValueError):
    pass


def get_integer(name, default, minimum=1):
    value = os.getenv(name, str(default))

    try:
        number = int(value)
    except ValueError:
        raise ConfigurationError(f"{name} must be an integer") from None

    if number < minimum:
        raise ConfigurationError(f"{name} must be at least {minimum}")

    return number


def get_float(name, default, minimum=0.0):
    value = os.getenv(name, str(default))

    try:
        number = float(value)
    except ValueError:
        raise ConfigurationError(f"{name} must be numeric") from None

    if not minimum <= number < float("inf"):
        raise ConfigurationError(f"{name} must be finite and at least {minimum}")

    return number


def get_required(name):
    value = os.getenv(name, "").strip()

    if not value:
        raise ConfigurationError(f"Missing required setting: {name}")

    return value


def validate_url(name, value, schemes):
    parsed = urlsplit(value)

    if parsed.scheme not in schemes or not parsed.hostname:
        raise ConfigurationError(f"{name} has an invalid URL or protocol")

    try:
        parsed.port
    except ValueError:
        raise ConfigurationError(f"{name} has an invalid port") from None

    return value


@dataclass(frozen=True)
class VisionSettings:
    database_url: str
    livekit_url: str
    worker_identity: str
    model_directory: Path
    image_storage_directory: Path
    paddleocr_model: str
    yolox_checkpoint: str
    detection_backend: str
    yolo_world_checkpoint: str
    open_vocabulary_classes: tuple[str, ...]
    embedding_model: str
    embedding_model_revision: str | None
    embedding_model_path: Path | None
    embedding_enabled: bool
    embedding_device: str
    embedding_local_files_only: bool
    sampling_fps: float
    max_queue_size: int
    selection_min_sharpness: float
    selection_min_novelty: float
    selection_min_information: float
    selection_max_evaluation_fps: float
    selection_max_retained_fps: float
    selection_refresh_seconds: float
    selection_history_size: int
    ocr_languages: tuple[str, ...]
    ocr_enabled: bool
    ocr_min_confidence: float
    ocr_model_directory: Path | None
    detection_enabled: bool
    detection_confidence: float
    retention_hours: int
    log_level: str
    inference_device: str
    enhancement_enabled: bool = True
    retention_batch_size: int = 200
    face_person_gate_enabled: bool = False
    yolo11_checkpoint: str = ""
    yoloe_checkpoint: str = ""

    @classmethod
    def from_env(cls):
        database_url = validate_url(
            "VISION_DATABASE_URL",
            get_required("VISION_DATABASE_URL"),
            ("postgresql", "postgresql+psycopg"),
        )

        livekit_url = validate_url(
            "VISION_LIVEKIT_URL",
            get_required("VISION_LIVEKIT_URL"),
            ("ws", "wss"),
        )

        identity = get_required("VISION_WORKER_IDENTITY")

        languages = tuple(
            lang.strip().lower()
            for lang in os.getenv("VISION_OCR_LANGUAGES", "en,fr").split(",")
        )

        if not languages or any(lang not in ("en", "fr") for lang in languages):
            raise ConfigurationError("VISION_OCR_LANGUAGES must contain en or fr")

        confidence = get_float("VISION_DETECTION_CONFIDENCE", 0.4)

        if confidence > 1:
            raise ConfigurationError("Detection confidence cannot exceed 1")

        detection_backend = os.getenv("VISION_DETECTION_BACKEND", "yolox").strip().lower()
        if detection_backend not in ("yolox", "open_vocabulary", "hybrid", "accurate"):
            raise ConfigurationError(
                "VISION_DETECTION_BACKEND must be yolox, open_vocabulary, hybrid, or accurate"
            )

        open_vocabulary_classes = tuple(
            item.strip().casefold()
            for item in os.getenv("VISION_OPEN_VOCABULARY_CLASSES", "").split(",")
            if item.strip()
        )
        if len(set(open_vocabulary_classes)) != len(open_vocabulary_classes):
            raise ConfigurationError("VISION_OPEN_VOCABULARY_CLASSES must not contain duplicates")

        selection_novelty = get_float(
            "VISION_SELECTION_MIN_NOVELTY", 0.06
        )
        selection_information = get_float(
            "VISION_SELECTION_MIN_INFORMATION", 0.15
        )
        if selection_novelty > 1 or selection_information > 1:
            raise ConfigurationError(
                "Selection novelty and information thresholds cannot exceed 1"
            )

        log_level = os.getenv("VISION_LOG_LEVEL", "INFO").upper()

        if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            raise ConfigurationError("Invalid VISION_LOG_LEVEL")

        device = os.getenv("VISION_INFERENCE_DEVICE", "cpu").lower()

        if device not in ("cpu", "cuda"):
            raise ConfigurationError("Inference device must be cpu or cuda")

        embedding_device = os.getenv("VISION_EMBEDDING_DEVICE", device).lower()
        if embedding_device not in ("cpu", "cuda"):
            raise ConfigurationError("Embedding device must be cpu or cuda")

        embedding_enabled = os.getenv("VISION_EMBEDDING_ENABLED", "false").lower() == "true"
        embedding_revision = os.getenv("VISION_EMBEDDING_MODEL_REVISION", "").strip() or None
        if embedding_enabled and embedding_revision is None:
            raise ConfigurationError(
                "VISION_EMBEDDING_MODEL_REVISION is required when embeddings are enabled"
            )

        embedding_path_value = os.getenv("VISION_EMBEDDING_MODEL_PATH", "").strip()
        embedding_path = (
            Path(embedding_path_value).expanduser().resolve()
            if embedding_path_value else None
        )
        if embedding_enabled and embedding_path is not None and not embedding_path.is_dir():
            raise ConfigurationError("VISION_EMBEDDING_MODEL_PATH must be an existing directory")

        local_data = Path(
            os.getenv(
                "LOCALAPPDATA",
                str(Path.home() / ".local" / "share"),
            )
        ) / "VISIONASSIST"

        return cls(
            database_url=database_url,
            livekit_url=livekit_url,
            worker_identity=identity,
            model_directory=Path(
                os.getenv("VISION_MODEL_DIR", "vision/models")
            ),
            image_storage_directory=Path(
                os.getenv(
                    "VISION_IMAGE_STORAGE_DIR",
                    str(local_data / "frames"),
                )
            ).expanduser().resolve(),
            paddleocr_model=os.getenv("VISION_PADDLEOCR_MODEL", "PP-OCRv5_mobile_det"),
            yolox_checkpoint=os.getenv(
                "VISION_YOLOX_CHECKPOINT",
                str(local_data / "yolox_nano.pth"),
            ),
            detection_backend=detection_backend,
            yolo11_checkpoint=os.getenv(
                "VISION_YOLO11_CHECKPOINT",
                str(local_data / "yolo11s.pt"),
            ),
            yoloe_checkpoint=os.getenv(
                "VISION_YOLOE_CHECKPOINT",
                str(local_data / "yoloe-11s-visionassist.pt"),
            ),
            yolo_world_checkpoint=os.getenv(
                "VISION_YOLO_WORLD_CHECKPOINT",
                str(local_data / "yolov8s-worldv2.pt"),
            ),
            open_vocabulary_classes=open_vocabulary_classes,
            embedding_model=os.getenv(
                "VISION_EMBEDDING_MODEL",
                "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
            ),
            embedding_model_revision=embedding_revision,
            embedding_model_path=embedding_path,
            embedding_enabled=embedding_enabled,
            embedding_device=embedding_device,
            embedding_local_files_only=(
                os.getenv("VISION_EMBEDDING_LOCAL_FILES_ONLY", "true").lower()
                != "false"
            ),
            sampling_fps=get_float("VISION_SAMPLING_FPS", 6.0, 0.01),
            max_queue_size=get_integer("VISION_MAX_QUEUE_SIZE", 60),
            selection_min_sharpness=get_float(
                "VISION_SELECTION_MIN_SHARPNESS", 40.0
            ),
            selection_min_novelty=selection_novelty,
            selection_min_information=selection_information,
            selection_max_evaluation_fps=get_float(
                "VISION_SELECTION_MAX_EVALUATION_FPS", 10.0, 0.01
            ),
            selection_max_retained_fps=get_float(
                "VISION_SELECTION_MAX_RETAINED_FPS", 10.0, 0.01
            ),
            selection_refresh_seconds=get_float(
                "VISION_SELECTION_REFRESH_SECONDS", 2.0, 0.01
            ),
            selection_history_size=get_integer(
                "VISION_SELECTION_HISTORY_SIZE", 20
            ),
            ocr_languages=languages,
            ocr_enabled=os.getenv("VISION_OCR_ENABLED", "false").lower() == "true",
            ocr_min_confidence=get_float("VISION_OCR_MIN_CONFIDENCE", 0.0),
            ocr_model_directory=(
                Path(os.environ["VISION_OCR_MODEL_DIR"]).expanduser().resolve()
                if os.getenv("VISION_OCR_MODEL_DIR") else None
            ),
            detection_enabled=(
                os.getenv("VISION_DETECTION_ENABLED", "false").lower() == "true"
            ),
            detection_confidence=confidence,
            retention_hours=get_integer("VISION_RETENTION_HOURS", 24, minimum=0),
            retention_batch_size=get_integer("VISION_RETENTION_BATCH_SIZE", 200),
            log_level=log_level,
            inference_device=device,
            enhancement_enabled=(
                os.getenv("VISION_IMAGE_ENHANCEMENT_ENABLED", "true").lower()
                == "true"
            ),
            face_person_gate_enabled=(
                os.getenv("VISION_FACE_PERSON_GATE_ENABLED", "false").lower()
                == "true"
            ),
        )


def configure_logging(level="INFO"):
    logging.basicConfig(
        level=getattr(logging, level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
