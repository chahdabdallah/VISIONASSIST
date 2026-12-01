"""Secure filesystem storage for selected vision frames."""

import os
import tempfile
from pathlib import Path
from uuid import UUID

import cv2
import numpy as np


class ImageStorageError(RuntimeError):
    pass


class ImageStore:
    def __init__(self, root_directory: str | Path):
        self.root = Path(root_directory).expanduser().resolve()

        if self.root == Path.cwd().resolve():
            raise ValueError("Image storage must use a dedicated directory")

        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, frame_id: UUID) -> Path:
        if not isinstance(frame_id, UUID):
            raise TypeError("frame_id must be a UUID")

        return self.root / f"{frame_id}.jpg"

    def save(self, frame_id: UUID, image: np.ndarray) -> str:
        path = self._path(frame_id)

        if not isinstance(image, np.ndarray):
            raise TypeError("Image must be a NumPy array")

        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("Image must be a BGR color image")

        if image.dtype != np.uint8:
            raise ValueError("Image must contain uint8 pixels")

        if image.shape[0] <= 0 or image.shape[1] <= 0:
            raise ValueError("Image dimensions must be positive")

        if path.exists():
            raise FileExistsError(f"Frame {frame_id} already exists")

        success, encoded = cv2.imencode(
            ".jpg",
            image,
            [cv2.IMWRITE_JPEG_QUALITY, 90],
        )

        if not success:
            raise ImageStorageError("JPEG encoding failed")

        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                suffix=".tmp",
                prefix=".frame-",
                dir=self.root,
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(encoded.tobytes())
                temporary.flush()
                os.fsync(temporary.fileno())

            os.link(temporary_path, path)

        except FileExistsError:
            raise

        except OSError as exc:
            raise ImageStorageError("Image file could not be saved") from exc

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

        return path.name

    def replace(self, frame_id: UUID, image: np.ndarray) -> str:
        """Atomically overwrite an existing frame (privacy re-redaction)."""
        path = self._path(frame_id)
        if not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[2] != 3 or image.dtype != np.uint8:
            raise ValueError("Image must be a uint8 BGR color image")
        if not path.exists():
            raise FileNotFoundError(f"Frame {frame_id} does not exist")
        success, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not success:
            raise ImageStorageError("JPEG encoding failed")
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", suffix=".tmp", prefix=".frame-", dir=self.root, delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(encoded.tobytes())
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, path)
            temporary_path = None
        except OSError as exc:
            raise ImageStorageError("Image file could not be replaced") from exc
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        return path.name

    def matches_image(self, frame_id: UUID, image: np.ndarray) -> bool:
        """Compare a retry against the exact JPEG previously saved."""
        path = self._path(frame_id)

        if not path.is_file():
            return False

        if not isinstance(image, np.ndarray):
            raise TypeError("Image must be a NumPy array")

        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("Image must be a BGR color image")

        if image.dtype != np.uint8:
            raise ValueError("Image must contain uint8 pixels")

        if image.shape[0] <= 0 or image.shape[1] <= 0:
            raise ValueError("Image dimensions must be positive")

        success, encoded = cv2.imencode(
            ".jpg",
            image,
            [cv2.IMWRITE_JPEG_QUALITY, 90],
        )

        if not success:
            raise ImageStorageError("JPEG encoding failed")

        return path.read_bytes() == encoded.tobytes()
    def load(self, frame_id: UUID) -> np.ndarray | None:
        path = self._path(frame_id)

        if not path.is_file():
            return None

        image = cv2.imread(str(path), cv2.IMREAD_COLOR)

        if image is None:
            raise ImageStorageError("Saved image cannot be decoded")

        return image

    def exists(self, frame_id: UUID) -> bool:
        return self._path(frame_id).is_file()

    def delete(self, frame_id: UUID) -> bool:
        path = self._path(frame_id)

        if not path.exists():
            return False

        if not path.is_file():
            raise ImageStorageError("Frame path is not a regular file")

        path.unlink()
        return True
