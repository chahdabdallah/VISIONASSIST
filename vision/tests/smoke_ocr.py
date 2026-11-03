import time
from pathlib import Path

import torch
from PIL import Image, ImageDraw, ImageFont
from paddleocr import PaddleOCR

OUTPUT_DIR = Path("test-data/vision/ocr")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

SAMPLES = {
    "en": "EMERGENCY EXIT",
    "fr": "ENTRÉE RÉSERVÉE",
}


def get_font(size=64):
    paths = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]

    for path in paths:
        if Path(path).exists():
            return ImageFont.truetype(path, size)

    raise FileNotFoundError("Arial font not found")


def create_image(language, text):
    image = Image.new("RGB", (1000, 240), "white")
    draw = ImageDraw.Draw(image)
    font = get_font()

    draw.text((45, 70), text, fill="black", font=font)

    path = OUTPUT_DIR / f"sign_{language}.png"
    image.save(path)

    print(f"Created image: {path}")
    return path


def run_ocr(language, image_path):
    print(f"\nLoading OCR model for {language}...")

    start = time.perf_counter()

    ocr = PaddleOCR(
        ocr_version="PP-OCRv5",
        lang=language,
        device="cpu",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )

    load_time = time.perf_counter() - start

    print(f"Running {language} recognition...")

    start = time.perf_counter()
    results = ocr.predict(str(image_path))
    inference_time = time.perf_counter() - start

    recognized = []

    for result in results:
        data = result.json
        if "res" in data:
            data = data["res"]

        texts = data.get("rec_texts", [])
        scores = data.get("rec_scores", [])

        for text, score in zip(texts, scores):
            recognized.append(text)
            print(f"Recognized: {text} (confidence: {float(score):.3f})")

    if not recognized:
        raise AssertionError(f"No text recognized for {language}")

    print(f"Model load time: {load_time:.3f} seconds")
    print(f"Inference time: {inference_time:.3f} seconds")

    return " ".join(recognized)


def main():
    for language, expected_text in SAMPLES.items():
        image_path = create_image(language, expected_text)
        recognized_text = run_ocr(language, image_path)

        print(f"Expected: {expected_text}")
        print(f"Detected: {recognized_text}")

    print("\nOCR smoke test completed.")
    print("Review recognized text against expected text above.")


if __name__ == "__main__":
    main()
