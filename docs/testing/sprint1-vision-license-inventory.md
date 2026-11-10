# Vision dependency and model source inventory

Reviewed 2026-11-05. This inventory records upstream declarations for the
selected Sprint 1 components. Package versions come from
`vision/requirements.txt`; tested inference results remain in
`m2-w1-vision-compatibility.md`. No weights are redistributed here.

| Component or checkpoint | Recorded license | Primary source |
| --- | --- | --- |
| YOLOX source, commit 6ddff4824372906469a7fae2dc3206c7aa4bbaee | Apache-2.0 | [Pinned LICENSE](https://github.com/Megvii-BaseDetection/YOLOX/blob/6ddff4824372906469a7fae2dc3206c7aa4bbaee/LICENSE) |
| PaddleOCR | Apache-2.0 | [Upstream LICENSE](https://github.com/PaddlePaddle/PaddleOCR/blob/main/LICENSE) |
| PaddlePaddle | Apache-2.0 | [Upstream LICENSE](https://github.com/PaddlePaddle/Paddle/blob/develop/LICENSE) |
| PaddleX | Apache-2.0 | [Upstream LICENSE](https://github.com/PaddlePaddle/PaddleX/blob/develop/LICENSE) |
| OpenCV 4.10.0 | Apache-2.0 | [Release LICENSE](https://github.com/opencv/opencv/blob/4.10.0/LICENSE) |
| PyTorch 2.9.1 | BSD-style, with third-party notices | [Release LICENSE](https://github.com/pytorch/pytorch/blob/v2.9.1/LICENSE) |
| Sentence Transformers | Apache-2.0 | [Upstream LICENSE](https://github.com/huggingface/sentence-transformers/blob/main/LICENSE) |
| paraphrase-multilingual-MiniLM-L12-v2 | Apache-2.0 | [Publisher model card](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) |
| PP-OCRv5_mobile_det | Apache-2.0 | [Publisher model card](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det) |
| en_PP-OCRv5_mobile_rec | Apache-2.0 | [Publisher model card](https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec) |
| latin_PP-OCRv5_mobile_rec | Apache-2.0 | [Publisher model card](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec) |

## Artifact identity and remaining review

The local multilingual MiniLM cache contains snapshot
`e8f8c211226b894fcb81acc59f3b34ba3efd5f42`. This identifies the available
cached revision; it does not prove that every historical run used that revision.
The team must approve and pin the intended checkpoint before treating the
embedding model/dimension decision as final.

YOLOX-Nano is downloaded from the official YOLOX release. Its tested SHA-256 is
recorded in the compatibility report and verified by the installer. The source
license was checked at the pinned commit. Separate checkpoint-specific terms
were not established from the release material reviewed here; do not describe
the weight license as independently cleared solely from the source LICENSE.

The Paddle checkpoint model cards explicitly declare their licenses. Record
actual downloaded checkpoint revisions/checksums during the next reproducibility
run. Mutable upstream links above identify declarations, not an immutable
license archive for every installed wheel.

The source inventory is improved but release clearance remains open: archive
licenses/notices for the actual packages and wheels, review bundled components,
resolve the YOLOX weight terms, and obtain owner approval. Retain applicable
license text, notices and attribution when distributing dependencies or models.
This is not a complete transitive dependency or redistribution audit.
