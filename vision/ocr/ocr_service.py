"""Local PaddleOCR adapter for selected BGR camera frames."""
from __future__ import annotations
import time, unicodedata
from collections.abc import Sequence
import numpy as np
from vision.interfaces import OCRService
from vision.storage.models import OCRResult, validate_image


def normalize_text(value: str) -> str:
    if not isinstance(value, str): raise TypeError("OCR text must be a string")
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


class PaddleOCRService(OCRService):
    """Lazy, CPU-capable PaddleOCR service; one model instance per worker."""
    DETECTION_MODEL = "PP-OCRv5_mobile_det"
    RECOGNITION_MODEL = "latin_PP-OCRv5_mobile_rec"

    def __init__(self, *, languages=("en", "fr"), min_confidence=0.0, engine=None, model_directory=None, cpu_threads=None):
        if not languages or any(x not in ("en", "fr") for x in languages): raise ValueError("OCR languages must be en and/or fr")
        if not 0 <= min_confidence <= 1: raise ValueError("min_confidence must be between zero and one")
        self.languages, self.min_confidence, self.model_directory = tuple(dict.fromkeys(languages)), float(min_confidence), model_directory
        self.cpu_threads = cpu_threads
        self._engine, self.last_duration_ms = engine, None

    @classmethod
    def local_model_dirs(cls, model_directory=None):
        """Already-downloaded model folders, so start-up never needs the network."""
        import os
        from pathlib import Path

        roots = []
        if model_directory:
            roots.append(Path(model_directory))
        if os.environ.get("PADDLE_PDX_CACHE_HOME"):
            roots.append(Path(os.environ["PADDLE_PDX_CACHE_HOME"]) / "official_models")
        roots.append(Path.home() / ".paddlex" / "official_models")
        found = {}
        for key, name in (("det", cls.DETECTION_MODEL), ("rec", cls.RECOGNITION_MODEL)):
            for root in roots:
                folder = root / name
                if (folder / "inference.pdiparams").is_file() and (folder / "inference.yml").is_file():
                    found[key] = folder
                    break
        return found

    @property
    def model_identifier(self): return "PaddleOCR multilingual Latin CPU"

    def _get_engine(self):
        if self._engine is not None: return self._engine
        import os
        local = self.local_model_dirs(self.model_directory)
        if len(local) == 2:
            # Skip PaddleX's start-up probe of four model hosting sites: with
            # a slow or filtered network it can stall model creation.
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        try: from paddleocr import PaddleOCR
        except ImportError as exc: raise RuntimeError("PaddleOCR is not installed in this environment") from exc
        options={"lang":"en","device":"cpu","use_doc_orientation_classify":False,
                 "use_doc_unwarping":False,"use_textline_orientation":False,
                 "text_detection_model_name":self.DETECTION_MODEL,
                 "text_recognition_model_name":self.RECOGNITION_MODEL}
        if "det" in local: options["text_detection_model_dir"]=str(local["det"])
        if "rec" in local: options["text_recognition_model_dir"]=str(local["rec"])
        if self.cpu_threads: options["cpu_threads"]=int(self.cpu_threads)
        # Detect text on at most 960 px (the long side of a 720p phone frame
        # is 1280): ~1.7x faster with no loss on sign-sized text.
        options["text_det_limit_type"]="max"
        options["text_det_limit_side_len"]=960
        try: self._engine=PaddleOCR(**options)
        except Exception as exc: raise RuntimeError("PaddleOCR model initialization failed") from exc
        return self._engine

    @staticmethod
    def _box(points):
        points=np.asarray(points,dtype=float)
        if points.shape != (4,2): raise ValueError("OCR bounding box must contain four points")
        x1,y1=points.min(axis=0); x2,y2=points.max(axis=0)
        return float(x1),float(y1),float(x2),float(y2)

    def recognize(self, image: np.ndarray) -> Sequence[OCRResult]:
        validate_image(image); started=time.perf_counter()
        engine = self._get_engine()
        try:
            # PaddleOCR 3.x exposes ``ocr`` as a compatibility wrapper, but
            # that wrapper no longer accepts the legacy ``cls`` argument.
            raw = engine.predict(image) if hasattr(engine, "predict") else engine.ocr(image, cls=True)
        except Exception as exc: raise RuntimeError("PaddleOCR inference failed") from exc
        results=[]
        for page in raw or []:
            # PaddleOCR 3.x prediction objects expose a JSON result.
            if hasattr(page, "json"):
                page = page.json.get("res", page.json)
                boxes, texts, scores = page.get("rec_boxes", []), page.get("rec_texts", []), page.get("rec_scores", [])
                for box, text, confidence in zip(boxes, texts, scores):
                    try:
                        x1,y1,x2,y2 = map(float, box); confidence=float(confidence)
                        if text and self.min_confidence <= confidence <= 1: results.append(OCRResult(str(text),normalize_text(str(text)),confidence,(x1,y1,x2,y2),None))
                    except (TypeError,ValueError): pass
                continue
            for item in page or []:
                try: points,(text,confidence)=item; text=str(text).strip(); confidence=float(confidence); box=self._box(points)
                except (TypeError,ValueError): continue
                if text and np.isfinite(confidence) and self.min_confidence <= confidence <= 1:
                    results.append(OCRResult(text,normalize_text(text),confidence,box,None))
        self.last_duration_ms=(time.perf_counter()-started)*1000
        return results
