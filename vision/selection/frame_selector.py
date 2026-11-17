"""Bounded, session-scoped selection of useful camera observations."""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import perf_counter
from uuid import UUID, uuid4

import cv2
import numpy as np

from vision.interfaces import FrameSelector
from vision.storage.models import FrameCandidate, SelectedFrame


@dataclass(frozen=True)
class SelectionDecision:
    selected: SelectedFrame | None
    rejection_reason: str | None
    sharpness: float | None
    novelty: float | None
    information: float | None
    brightness: float | None
    contrast: float | None
    evaluation_ms: float


@dataclass(frozen=True)
class SelectorMetrics:
    frames_received: int
    frames_evaluated: int
    frames_accepted: int
    frames_rejected: int
    invalid_frames: int
    latest_accepted_at: datetime | None
    average_evaluation_ms: float
    rejection_reasons: dict[str, int]
    current_buffer_occupancy: int


@dataclass
class _State:
    hashes: deque[np.ndarray]
    images: deque[np.ndarray]
    last_evaluated: datetime | None = None
    last_accepted: datetime | None = None
    current: SelectedFrame | None = None


class QualityFrameSelector(FrameSelector):
    """Retain sharp, novel camera frames and keep no unbounded raw history.

    ``select`` preserves the established worker API. ``evaluate`` is the
    diagnostics API: it gives every evaluated candidate a decision/reason.
    """
    def __init__(self, *, min_sharpness=40.0, min_novelty=0.06,
                 min_information=0.15, comparison_size=64,
                 max_evaluation_fps=2.0, max_retained_fps=1.0,
                 unchanged_scene_spacing_seconds=2.0, refresh_seconds=8.0,
                 history_size=20, duplicate_hash_distance=4,
                 duplicate_ssim=0.85, min_brightness=12.0,
                 max_brightness=245.0, blur_floor_ratio=0.2,
                 sharper_copy_ratio=1.5, motion_gap_seconds=0.5):
        values = (min_sharpness, min_novelty, min_information, max_evaluation_fps,
                  max_retained_fps, unchanged_scene_spacing_seconds, refresh_seconds,
                  min_brightness, max_brightness)
        if any(not isinstance(v, (int, float)) or not np.isfinite(v) for v in values):
            raise TypeError("Selector settings must be finite numbers")
        if min_sharpness < 0 or max_evaluation_fps <= 0 or max_retained_fps <= 0:
            raise ValueError("Invalid sharpness threshold or rate")
        if not 0 <= min_novelty <= 1 or not 0 <= min_information <= 1:
            raise ValueError("Novelty and information must be between zero and one")
        if comparison_size < 8 or history_size < 1 or duplicate_hash_distance < 0:
            raise ValueError("Invalid comparison or history size")
        if not 0 <= duplicate_ssim <= 1 or min_brightness >= max_brightness:
            raise ValueError("Invalid similarity or brightness threshold")
        self.min_sharpness, self.min_novelty = float(min_sharpness), float(min_novelty)
        self.min_information, self.comparison_size = float(min_information), int(comparison_size)
        self.max_evaluation_fps, self.max_retained_fps = float(max_evaluation_fps), float(max_retained_fps)
        self.unchanged_scene_spacing_seconds, self.refresh_seconds = float(unchanged_scene_spacing_seconds), float(refresh_seconds)
        self.history_size, self.duplicate_hash_distance = int(history_size), int(duplicate_hash_distance)
        self.duplicate_ssim, self.min_brightness, self.max_brightness = float(duplicate_ssim), float(min_brightness), float(max_brightness)
        if not 0 < blur_floor_ratio <= 1 or sharper_copy_ratio < 1 or motion_gap_seconds < 0:
            raise ValueError("Invalid blur handling configuration")
        # Below this the frame is a smear (fast motion): never useful.
        self.blur_floor_ratio = float(blur_floor_ratio)
        # A copy of the kept view this much sharper is kept too (the camera
        # settles on a sign a moment after the user points at it).
        self.sharper_copy_ratio = float(sharper_copy_ratio)
        # A new but blurry view is kept unless a frame was kept this recently,
        # so walking fast still leaves no gap in what was seen.
        self.motion_gap_seconds = float(motion_gap_seconds)
        self._sessions: dict[UUID, _State] = {}
        self._received = self._evaluated = self._accepted = self._invalid = 0
        self._total_ms = 0.0
        self._reasons: Counter[str] = Counter()

    def _state(self, session_id: UUID):
        return self._sessions.setdefault(session_id, _State(deque(maxlen=self.history_size), deque(maxlen=self.history_size)))

    def _hash(self, gray: np.ndarray):
        """Stable DCT perceptual hash; avoids retaining full-resolution frames."""
        dct = cv2.dct(cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32))[:8, :8]
        return (dct > np.median(dct.flat[1:])).astype(np.uint8).ravel()

    @staticmethod
    def _ssim(a, b):
        a, b = a.astype(float), b.astype(float)
        c1, c2 = 6.5025, 58.5225
        ma, mb, va, vb = a.mean(), b.mean(), a.var(), b.var()
        covariance = ((a - ma) * (b - mb)).mean()
        return float(((2 * ma * mb + c1) * (2 * covariance + c2)) / ((ma * ma + mb * mb + c1) * (va + vb + c2)))

    def _reject(self, reason, started, **values):
        self._reasons[reason] += 1
        return SelectionDecision(None, reason, evaluation_ms=(perf_counter() - started) * 1000, **values)

    def evaluate(self, frame: FrameCandidate):
        self._received += 1
        started = perf_counter()
        empty = dict(sharpness=None, novelty=None, information=None, brightness=None, contrast=None)
        if not isinstance(frame, FrameCandidate):
            self._invalid += 1
            return self._reject("invalid", started, **empty)
        state, now = self._state(frame.session_id), frame.received_at
        if state.last_evaluated and now - state.last_evaluated < timedelta(seconds=1 / self.max_evaluation_fps):
            return self._reject("evaluation_rate_limited", started, **empty)
        state.last_evaluated = now
        self._evaluated += 1
        image = frame.image
        if image.ndim != 3 or image.shape[2] != 3 or image.dtype != np.uint8 or not image.size:
            self._invalid += 1
            return self._reject("invalid", started, **empty)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        brightness, contrast = float(gray.mean()), float(gray.std())
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        comparison = cv2.resize(gray, (self.comparison_size, self.comparison_size), interpolation=cv2.INTER_AREA)
        hist = np.bincount(gray.ravel(), minlength=256).astype(float); probabilities = hist[hist > 0] / gray.size
        entropy = -float(np.sum(probabilities * np.log2(probabilities)))
        edges = float(np.count_nonzero(cv2.Canny(gray, 80, 160)) / gray.size)
        information = float(np.clip(0.65 * entropy / 8 + 0.35 * min(1, edges / .18), 0, 1))
        values = dict(sharpness=sharpness, information=information, brightness=brightness, contrast=contrast)
        if brightness < self.min_brightness: return self._reject("underexposed", started, novelty=None, **values)
        if brightness > self.max_brightness: return self._reject("overexposed", started, novelty=None, **values)
        if sharpness < self.min_sharpness * self.blur_floor_ratio and state.current: return self._reject("blurred", started, novelty=None, **values)
        if information < self.min_information: return self._reject("uninformative", started, novelty=None, **values)
        blurry = sharpness < self.min_sharpness
        fingerprint = self._hash(gray)
        distances = [int(np.count_nonzero(fingerprint != old)) for old in state.hashes]
        # Compare with the most recently kept frame: returning to a scene seen
        # minutes ago is a new current view and must be stored now, not only
        # after the refresh interval. Older history still feeds novelty.
        similarity = self._ssim(comparison, state.images[-1]) if state.images else 0.0
        novelty = 1.0 if not distances else min(distances) / fingerprint.size
        refresh_due = not state.last_accepted or now - state.last_accepted >= timedelta(seconds=self.refresh_seconds)
        # SSIM is robust to the small pixel changes of a held phone view. A
        # hash is still recorded and used as a novelty signal, but a hash
        # change alone must not turn sensor noise into a new observation.
        duplicate = similarity >= self.duplicate_ssim
        since_kept = now - state.last_accepted if state.last_accepted else None
        if duplicate and not refresh_due:
            sharper_copy = (
                not blurry and state.current is not None
                and sharpness >= (state.current.sharpness_score or 0) * self.sharper_copy_ratio
            )
            if not sharper_copy:
                return self._reject("duplicate", started, novelty=novelty, **values)
        elif (not duplicate and blurry and since_kept is not None
              and since_kept < timedelta(seconds=self.motion_gap_seconds)):
            # Motion burst: a sharper frame of this moment was just kept.
            return self._reject("blurred", started, novelty=novelty, **values)
        if state.last_accepted and now - state.last_accepted < timedelta(seconds=1 / self.max_retained_fps): return self._reject("retention_rate_limited", started, novelty=novelty, **values)
        selected = SelectedFrame(uuid4(), frame.session_id, now, image.copy(), sharpness, novelty, information)
        state.hashes.append(fingerprint); state.images.append(comparison.copy()); state.current = selected; state.last_accepted = now
        self._accepted += 1; elapsed = (perf_counter() - started) * 1000; self._total_ms += elapsed
        return SelectionDecision(selected, None, sharpness, novelty, information, brightness, contrast, elapsed)

    def select(self, frame):
        if not isinstance(frame, FrameCandidate):
            raise TypeError("Expected a FrameCandidate")
        return self.evaluate(frame).selected

    def current_frame(self, session_id, *, now=None):
        state = self._sessions.get(session_id)
        if not state or not state.current: return None
        now = now or datetime.now(state.current.captured_at.tzinfo)
        if now - state.current.captured_at >= timedelta(seconds=self.refresh_seconds): state.current = None
        return state.current

    def metrics(self):
        latest = [s.last_accepted for s in self._sessions.values() if s.last_accepted]
        return SelectorMetrics(self._received, self._evaluated, self._accepted, sum(self._reasons.values()), self._invalid,
            max(latest) if latest else None, self._total_ms / self._evaluated if self._evaluated else 0.0,
            dict(self._reasons), sum(s.current is not None for s in self._sessions.values()))

    def reset(self, session_id=None):
        if session_id is None: self._sessions.clear()
        else: self._sessions.pop(session_id, None)
