# Sprint 2 Task 1 Frame Selection Report

## Implemented behavior

The selector evaluates bounded LiveKit candidates independently for each
session. It measures brightness, contrast, Laplacian sharpness, entropy/edge
information, DCT perceptual-hash distance, and SSIM. It admits at most two
candidates per second and retains at most one frame per second. The 20-entry
retained-frame history and current-scene buffer are both bounded and cleared
on session reset.

Duplicate suppression requires both a close perceptual fingerprint and high
SSIM. This prevents a fingerprint collision by itself from suppressing a new
readable sign or meaningful scene change. Rejected images are never retained.

## Reproducible labeled benchmark

Run:

```powershell
.venv\Scripts\python.exe vision\scripts\benchmark_frame_selection.py
```

The deterministic 50-candidate fixture set contains 10 new detailed scenes,
10 exact duplicates, 10 dark frames, 10 overexposed frames, and 10 blurred
frames. Latest result is stored in
`docs/testing/m2-w2-t1-frame-selection-benchmark.json`:

- Precision: 1.000
- Recall: 1.000
- Retention rate: 10/50 (20%)
- Average accepted-frame evaluation time: recorded in the generated report
- Rejection distribution: duplicate 10, underexposed 10, overexposed 10,
  blurred 10

## Automated verification

The relevant selector/configuration/processing tests pass (30 tests). The
full vision suite previously passed with 136 tests and 5 intentional skips.

## Remaining physical verification

Physical Android/LiveKit verification completed on 2026-11-05. The worker
remained connected with queue depth 0. During a held view it persisted 5
selected frames over 20 seconds rather than every incoming candidate. When a
new readable sign was presented, persisted selected frames increased from 32
to 41 over 12 seconds, confirming that meaningful scene changes are retained.
