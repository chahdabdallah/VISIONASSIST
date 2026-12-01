import time
from pathlib import Path

import torch
from paddleocr import PaddleOCR

SAMPLES = {
    "en": ("EMERGENCY EXIT", Path("test-data/vision/ocr/sign_en.png")),
    "fr": ("ENTRÉE RÉSERVÉE", Path("test-data/vision/ocr/sign_fr.png")),
}


def get_text(results):
    lines = []

    for result in results:
        data = result.json
        if "res" in data:
            data = data["res"]

        lines.extend(data.get("rec_texts", []))

    return " ".join(lines)


def main():
    for language, (expected, path) in SAMPLES.items():
        if not path.exists():
            raise FileNotFoundError(path)

        print(f"\nTesting mobile OCR: {language}")

        start = time.perf_counter()

        recognition_models = {
            "en": "en_PP-OCRv5_mobile_rec",
            "fr": "latin_PP-OCRv5_mobile_rec",
        }

        ocr = PaddleOCR(
            device="cpu",
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name=recognition_models[language],
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )

        print("Model initialization:", round(time.perf_counter() - start, 3), "s")

        for run in range(1, 3):
            start = time.perf_counter()
            results = ocr.predict(str(path))
            duration = time.perf_counter() - start
            detected = get_text(results)

            print(f"Run {run}: {duration:.3f} s")
            print("Expected:", expected)
            print("Detected:", detected)
            print("Exact match:", detected.strip() == expected)

            assert detected.strip() == expected, (
                f"{language} OCR mismatch on run {run}: {detected!r}"
            )

    print("\nMobile OCR benchmark: PASSED")


if __name__ == "__main__":
    main()
