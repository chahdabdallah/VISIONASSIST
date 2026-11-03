# Required resource and license evidence (not invented)

Current machine: Intel Core Ultra 7 155U, 16 GB installed RAM, CPU-only, Python 3.11.9 Windows x64. Prior evidence includes single-image YOLOX-Nano CPU ~0.219s, warm mobile OCR ~0.48–0.49s, three embedding samples ~0.983s, and language/detection/database smoke tests. They do not establish peak process RAM or cached startup times.

Record observed process RSS/peak after loading each model (e.g. Task Manager Details or `psutil.Process().memory_info().rss`) and fresh vs cached model initialization separately. If these are unmeasured, leave them explicitly unverified; do not guess.

For licenses, inspect distribution license files and each model card/checkpoint release terms for: PaddlePaddle, PaddleOCR/PaddleX + v5 det/English/Latin recognition, Megvii YOLOX code + Nano pretrained weights, sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2, PyTorch/torchvision, OpenCV and pgvector. Record license identifier, source URL, and any redistribution/attribution restrictions after review. The earlier compatibility report is provisional, not a legal clearance.

## Installed dependency metadata verification

The following package metadata was inspected on the demonstration
laptop using pip show.

| Package | Installed version | Reported license |
|---|---|---|
| paddlepaddle | 3.2.0 | Apache Software License |
| paddleocr | 3.2.0 | Apache License 2.0 |
| paddlex | 3.2.1 | Apache 2.0 |
| torch | 2.9.1+cpu | BSD-3-Clause |
| torchvision | 0.24.1+cpu | BSD |
| sentence-transformers | 6.2.0 | Not supplied in inspected output |
| pgvector Python package | 0.5.1 | Not supplied in inspected output |

The exact package name opencv-python was not found.
An alternative OpenCV distribution may be installed.

Package metadata is not proof that all pretrained checkpoints
can be redistributed under the same terms.

### Resource evidence

Previously observed CPU timings:
- YOLOX-Nano single-image inference: approximately 0.219 seconds.
- Warm mobile OCR: approximately 0.48-0.49 seconds.
- Three embedding samples: approximately 0.983 seconds.

These are observations from the existing compatibility testing.
They are not complete end-to-end latency measurements.

Peak combined memory, independent model startup memory, and
cold-versus-cached initialization costs remain unmeasured.

### Outstanding checkpoint approvals

Before distributing pretrained model files, confirm the original
release terms and any attribution or redistribution requirements
for the selected PaddleOCR checkpoints, YOLOX-Nano weights and
multilingual MiniLM checkpoint.

This report records technical evidence, not legal clearance.
