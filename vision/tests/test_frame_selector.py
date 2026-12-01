from datetime import datetime, timedelta, timezone
from uuid import uuid4

import numpy as np
import pytest

from vision.selection.frame_selector import QualityFrameSelector
from vision.storage.models import FrameCandidate


def candidate(image, session_id=None, received_at=None):
    session_id = session_id or uuid4()
    return FrameCandidate(
        session_id=session_id,
        received_at=received_at or datetime.now(timezone.utc),
        image=image,
        width=image.shape[1],
        height=image.shape[0],
        source_participant=f"camera_{session_id}",
        track_sid="camera-track",
    )


def detailed_image(seed=1):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, (96, 128, 3), dtype=np.uint8)


def test_selects_detailed_first_frame_with_scores_and_owned_image():
    image = detailed_image()
    frame = candidate(image)
    selected = QualityFrameSelector().select(frame)

    assert selected is not None
    assert selected.session_id == frame.session_id
    assert selected.captured_at == frame.received_at
    assert selected.sharpness_score >= 40
    assert selected.novelty_score == 1
    assert 0.15 <= selected.information_score <= 1
    assert not np.shares_memory(selected.image, image)


def test_rejects_blurry_uninformative_frame():
    image = np.full((96, 128, 3), 127, dtype=np.uint8)
    assert QualityFrameSelector().select(candidate(image)) is None


def test_suppresses_duplicate_and_accepts_changed_scene():
    session_id = uuid4()
    selector = QualityFrameSelector(min_novelty=0.03)
    first = detailed_image(10)
    moment = datetime.now(timezone.utc)

    assert selector.select(candidate(first, session_id, moment)) is not None
    assert selector.select(candidate(first.copy(), session_id, moment + timedelta(seconds=1))) is None
    assert selector.select(candidate(detailed_image(11), session_id, moment + timedelta(seconds=2))) is not None


def test_novelty_history_is_session_scoped_and_resettable():
    image = detailed_image()
    first_session = uuid4()
    second_session = uuid4()
    selector = QualityFrameSelector()

    assert selector.select(candidate(image, first_session)) is not None
    assert selector.select(candidate(image, first_session)) is None
    assert selector.select(candidate(image, second_session)) is not None
    selector.reset(first_session)
    assert selector.select(candidate(image, first_session)) is not None


@pytest.mark.parametrize(
    "arguments",
    [
        {"min_sharpness": -1},
        {"min_novelty": 1.1},
        {"min_information": float("nan")},
        {"comparison_size": 4},
    ],
)
def test_rejects_invalid_configuration(arguments):
    with pytest.raises((TypeError, ValueError)):
        QualityFrameSelector(**arguments)


def test_rejects_non_candidate():
    with pytest.raises(TypeError):
        QualityFrameSelector().select(object())


def test_evaluation_limit_reports_a_non_sensitive_reason():
    selector = QualityFrameSelector()
    session_id = uuid4()
    moment = datetime.now(timezone.utc)
    assert selector.evaluate(candidate(detailed_image(), session_id, moment)).selected
    decision = selector.evaluate(candidate(detailed_image(2), session_id, moment + timedelta(milliseconds=100)))
    assert decision.rejection_reason == "evaluation_rate_limited"
    assert selector.metrics().rejection_reasons["evaluation_rate_limited"] == 1


def test_current_scene_expires_and_session_reset_clears_all_state():
    selector = QualityFrameSelector(refresh_seconds=3)
    session_id = uuid4()
    moment = datetime.now(timezone.utc)
    selected = selector.select(candidate(detailed_image(), session_id, moment))
    assert selector.current_frame(session_id, now=moment + timedelta(seconds=2)) == selected
    assert selector.current_frame(session_id, now=moment + timedelta(seconds=3)) is None
    selector.reset(session_id)
    assert selector.metrics().current_buffer_occupancy == 0


def test_brightness_and_blur_have_explicit_decisions():
    selector = QualityFrameSelector()
    session_id = uuid4()
    moment = datetime.now(timezone.utc)
    dark = np.zeros((96, 128, 3), dtype=np.uint8)
    assert selector.evaluate(candidate(dark, session_id, moment)).rejection_reason == "underexposed"
    assert selector.select(candidate(detailed_image(), session_id, moment + timedelta(seconds=1)))
    flat = np.full((96, 128, 3), 127, dtype=np.uint8)
    assert selector.evaluate(candidate(flat, session_id, moment + timedelta(seconds=2))).rejection_reason == "blurred"
