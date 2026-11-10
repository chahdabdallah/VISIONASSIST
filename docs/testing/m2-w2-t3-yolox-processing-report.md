# M2-W2-T3 — YOLOX observation pipeline report

Date: 2026-11-05

## Delivered

- `YOLOXObjectDetector` loads the local YOLOX-Nano COCO checkpoint lazily on
  CPU, validates frames, letterboxes input, applies YOLOX NMS, restores source
  coordinates, clips boxes, and emits only valid COCO `DetectionResult` rows.
- The selected-frame worker now persists an original JPEG first, changes the
  frame from `pending` to `processing`, runs enabled OCR and detection
  independently, persists their rows, then records `completed` or `failed`.
- An OCR or detector failure retains results from the other analyzer and is
  visible through the worker health counters and frame status. The bounded
  frame buffer and its recovery behavior remain unchanged.
- Detection is deliberately opt-in through `VISION_DETECTION_ENABLED=true`.
  The default uses the local `%LOCALAPPDATA%\VISIONASSIST\yolox_nano.pth`
  checkpoint; no cloud inference or face recognition is used.

## Automated evidence

| Check | Result |
| --- | --- |
| YOLOX unit tests: labels, clipping, confidence filtering, invalid input, missing checkpoint | Passed |
| Worker pipeline: selected frame → image → OCR + objects → completion | Passed |
| Detector-only failure preserves OCR and records `failed` | Passed |
| Persistence regression tests | Passed |
| Focused Task 3 suite | **19 passed** |
| Expanded focused suite including configuration | **23 passed** |

The official YOLOX-Nano checkpoint was downloaded from the pinned upstream
release and SHA-256 verified as
`CD28F55FBBC1829F99D9AC9B38A16D259A22889739C8728EA877610201FEFF7B`.
It loaded on CPU and ran inference successfully. The repository's
`test-data/vision/common_objects.png` is a coloured-shape fixture, so an empty
detection result is expected and confirms it does not create a false object.

## Live verification status

The Android demonstration phone was connected and authorized over USB, the
LiveKit container was running, and the local backend started with OCR and
object detection enabled. The release APK was rebuilt with the active Wi-Fi
LAN address (rather than a VMware virtual-adapter address), installed, and
connected with a fresh scoped publisher token.

The phone showed **Status: Connected** and a rear-camera preview. The backend
reported an active session with `camera_publishing: true`, and the worker
reported `processing` with its bounded queue active. Direct PostgreSQL
verification for that live session found:

| Persisted result | Count |
| --- | ---: |
| Completed selected frames | 9 |
| OCR rows | 91 |
| YOLOX object rows | 22 |

Observed COCO labels included `book`, `keyboard`, `person`, `orange`,
`remote`, `chair`, and `dining table`. OCR rows included recognized French
text with stored confidences. The PostgreSQL integration suite also passed
**2/2**. The temporary live session was then asked to stop; no production data
or credentials were changed or recorded in this report.
