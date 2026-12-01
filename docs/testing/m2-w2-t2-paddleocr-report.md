# Sprint 2 Task 2 PaddleOCR Report

## Runtime

The local CPU path uses PaddleOCR 3.2.0 and PaddlePaddle 3.2.0 with the cached
`PP-OCRv5_mobile_det` detector and `latin_PP-OCRv5_mobile_rec` recognizer.
Document orientation, unwarping, and text-line orientation components are
disabled because this task reads selected camera frames rather than documents.

## Fixture evaluation

Real local inference was run against the checked-in sign fixtures.

| Fixture | Expected text | OCR output | Confidence | Cold duration |
| --- | --- | --- | --- | --- |
| english_sign.png | EMERGENCY EXIT | EMERGENCY EXIT | 1.000 | 38.8 s |
| french_sign.png | ENTRÉE RÉSERVÉE | ENTRÉE RÉSERVÉE | 0.995 | 35.7 s |

Both examples were exact text matches. The measured values include initial CPU
model loading; warm-worker latency must be measured in the phone-stream run.

## Data handling

The service preserves original display text, emits a case-folded Unicode-safe
search representation, returns one OCR result per region with image-relative
bounding boxes and confidence, and persists those results through the existing
idempotent `frame_ocr` repository method.

## Live phone and database verification

An Android camera session was streamed through LiveKit into the OCR-enabled
vision worker. PostgreSQL recorded 24 completed selected frames and 207 linked
`frame_ocr` regions. This verifies the phone-to-LiveKit-to-selector-to-PaddleOCR
to-database path using the same stable frame identifiers.

## Limits

OCR confidence is a model score, not proof of correctness. Blurry, angled,
small, reflective, handwritten, or low-light text can produce no result or an
incorrect result. The service returns an empty list for no recognized text and
raises a recoverable error for an inference failure.
