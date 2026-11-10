# Frame selection

`QualityFrameSelector` is the session-scoped admission gate between the
bounded LiveKit candidate queue and downstream vision processing. It never
stores rejected images and does not depend on LiveKit, FastAPI, SQLAlchemy,
OCR, or object detection.

## Initial configuration

- Evaluate at most 2 candidates per second.
- Retain at most 1 frame per second.
- Keep fingerprints and comparison images for the 20 most recently retained
  frames in each session.
- Reject severely dark or overexposed frames, then reject blurred frames when
  a current usable observation exists.
- Use Laplacian variance for sharpness, DCT perceptual fingerprints plus SSIM
  for duplicate confirmation (initial Hamming threshold: 4/64; SSIM: 0.85), and a weighted entropy/edge-density information
  score.
- Refresh a static scene after 8 seconds so useful evidence is not suppressed
  forever.

The selector exposes `evaluate()` for a structured decision and non-sensitive
reason, while `select()` remains the worker-compatible convenience API. Its
session-scoped current-frame buffer expires with the refresh policy and is
cleared on `reset(session_id)`.

Scores are quality signals, not proof that text is readable or that a detected
object is semantically correct. Thresholds are initial controls and must be
measured against the Sprint 2 labeled and real-camera evaluation set.
