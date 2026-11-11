"""Local, evidence-grounded Qwen/Piper answer stage for persisted questions."""

from __future__ import annotations

import asyncio
import base64
from io import BytesIO
import json
import logging
from pathlib import Path
import re
import time
import unicodedata
import urllib.request
import wave
from datetime import timedelta

from sqlalchemy import select

from backend.app.models.questions import Answer
from backend.app.services.audio_storage import PrivateAudioStore
from backend.app.services.question_jobs import (
    QuestionJobError,
    advance_question,
    leased_question,
    renew_question_lease,
)
from database.base import utc_now


logger = logging.getLogger(__name__)


class LocalAnswerPipeline:
    """Generate a brief visual answer and private WAV using local models."""

    def __init__(
        self,
        session_factory,
        audio_store: PrivateAudioStore,
        *,
        model_directory: str | Path,
        model_url: str,
        model_name: str,
        model_timeout_seconds: float,
        audio_retention_seconds: int,
    ):
        self.session_factory = session_factory
        self.audio_store = audio_store
        self.model_directory = Path(model_directory).expanduser()
        self.model_url = model_url.rstrip("/")
        self.model_name = model_name
        self.model_timeout_seconds = model_timeout_seconds
        self.audio_retention_seconds = audio_retention_seconds
        self._voices = {}

    async def renew_lease(self, job):
        """Keep a long local inference alive while preserving DB lease checks."""
        while True:
            await asyncio.sleep(25)
            try:
                renewed = await asyncio.to_thread(self._renew_once, job)
            except Exception:
                renewed = False
            if not renewed:
                return

    def _renew_once(self, job):
        with self.session_factory() as db:
            renew_question_lease(
                db, job.question_id, job.worker_id, lease_seconds=90,
            )
            db.commit()
        return True

    async def process(self, job, selection):
        """Finish generating/synthesizing after evidence was durably selected."""
        started = time.monotonic()
        answer_audio_key = None
        stage = "answer generation"
        try:
            question = await asyncio.to_thread(self._read_question, job)
            generation_started = time.monotonic()
            answer_text, uncertain, answer_source = await asyncio.to_thread(
                self._generate_answer,
                question["transcript"],
                question["language"],
                selection.evidence,
                question["anchor"],
            )
            logger.info(
                "Question %s answer generated via %s in %.1f seconds (%d evidence frames).",
                job.question_id,
                answer_source,
                time.monotonic() - generation_started,
                min(len(selection.evidence), 5 if answer_source == "ocr" else 1),
            )
            await asyncio.to_thread(
                self._begin_synthesis, job, answer_text, uncertain,
            )
            stage = "speech synthesis"
            synthesis_started = time.monotonic()
            wav_bytes = await asyncio.to_thread(
                self._synthesize,
                answer_text,
                question["language"],
                selection.evidence,
            )
            logger.info(
                "Question %s speech synthesis finished in %.1f seconds; total answer time %.1f seconds.",
                job.question_id,
                time.monotonic() - synthesis_started,
                time.monotonic() - started,
            )
            if not wav_bytes or len(wav_bytes) > 10 * 1024 * 1024:
                raise RuntimeError("ANSWER_AUDIO_INVALID")
            stage = "answer audio storage"
            answer_audio_key = await asyncio.to_thread(
                self.audio_store.save, wav_bytes,
            )
            stage = "answer completion"
            await asyncio.to_thread(
                self._complete,
                job,
                answer_audio_key,
                {item.frame_id for item in selection.evidence[:3]},
            )
            answer_audio_key = None
        except Exception as error:
            code = str(error) if str(error).startswith("ANSWER_") else "ANSWER_GENERATION_FAILED"
            if code not in {
                "ANSWER_MODEL_UNAVAILABLE",
                "ANSWER_MODEL_INVALID_RESULT",
                "ANSWER_AUDIO_UNAVAILABLE",
                "ANSWER_AUDIO_INVALID",
            }:
                code = "ANSWER_GENERATION_FAILED"
            logger.warning(
                "Question %s %s failed (%s; %s).",
                job.question_id,
                stage,
                code,
                type(error).__name__,
            )
            await asyncio.to_thread(self._fail, job, code)
        finally:
            if answer_audio_key is not None:
                try:
                    await asyncio.to_thread(self.audio_store.delete, answer_audio_key)
                except OSError:
                    logger.warning("Uncommitted answer audio cleanup will retry.")

    def _read_question(self, job):
        with self.session_factory() as db:
            question = leased_question(db, job.question_id, job.worker_id)
            if question.status != "generating":
                raise QuestionJobError("Question is not ready for generation.")
            return {
                "transcript": question.transcript,
                "language": question.language,
                "anchor": question.created_at,
            }

    @staticmethod
    def _compact_image(data):
        """Bound VLM visual tokens without changing the stored evidence."""
        from PIL import Image

        with Image.open(BytesIO(data)) as image:
            image = image.convert("RGB")
            image.thumbnail((640, 640), Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(output, format="JPEG", quality=78, optimize=True)
            return output.getvalue()

    @staticmethod
    def _text_question(transcript, language):
        normalized = unicodedata.normalize("NFKC", transcript).casefold()
        terms = (
            ("text", "word", "words", "read", "reading", "written", "letters", "inscription")
            if language == "en"
            else ("texte", "mot", "mots", "lire", "lis", "écrit", "écrite", "inscription")
        )
        if any(re.search(rf"\b{re.escape(term)}\b", normalized) for term in terms):
            return True
        if language == "en":
            return bool(
                re.search(r"\b(sign|label|poster|notice)\b", normalized)
                and re.search(r"\b(say|says|read|written|text|words)\b", normalized)
            )
        return bool(
            re.search(r"\b(panneau|affiche|étiquette)\b", normalized)
            and re.search(r"\b(dit|lire|écrit|indique|texte|mots)\b", normalized)
        )

    @staticmethod
    def _ocr_regions(evidence, *, max_frames=5, max_regions=20):
        regions = []
        seen = set()
        for frame_index, item in enumerate(evidence[:max_frames]):
            frame_regions = [
                region for region in item.ocr
                if isinstance(region, dict)
                and isinstance(region.get("text"), str)
                and region["text"].strip()
            ]

            def reading_order(region):
                box = region.get("bounding_box")
                if not isinstance(box, (list, tuple)) or len(box) < 2:
                    return (0.0, 0.0)
                try:
                    return (float(box[1]), float(box[0]))
                except (TypeError, ValueError):
                    return (0.0, 0.0)

            frame_regions.sort(key=reading_order)
            for region in frame_regions:
                text = " ".join(region["text"].split())
                try:
                    confidence = float(region.get("confidence", 0))
                except (TypeError, ValueError):
                    confidence = 0
                if confidence < 0.35:
                    continue
                key = unicodedata.normalize("NFKC", text).casefold()
                if key in seen:
                    continue
                seen.add(key)
                regions.append({
                    "text": text,
                    "confidence": confidence,
                    "language": region.get("language"),
                    "frame_index": frame_index,
                })
                if len(regions) >= max_regions:
                    return regions
        return regions

    @staticmethod
    def _guess_text_language(text, default_language):
        normalized = unicodedata.normalize("NFKC", text).casefold()
        if re.search(r"[àâçéèêëîïôùûüÿœæ]", normalized):
            return "fr"
        tokens = re.findall(r"[a-zÀ-ÿ]+", normalized)
        french = {
            "à", "au", "aux", "avec", "ce", "ces", "dans", "de", "des", "du",
            "elle", "en", "et", "est", "être", "il", "la", "le", "les", "ma",
            "mais", "mes", "mon", "ou", "par", "pas", "petit", "petite", "petits",
            "pour", "sur", "un", "une", "sportif", "sportifs", "copain", "guide",
        }
        english = {
            "a", "an", "and", "are", "as", "at", "be", "book", "for", "from", "has",
            "in", "is", "it", "of", "on", "or", "the", "this", "to", "was", "with",
        }
        fr_score = sum(token in french for token in tokens)
        en_score = sum(token in english for token in tokens)
        if fr_score > en_score:
            return "fr"
        if en_score > fr_score:
            return "en"
        return default_language

    @staticmethod
    def _answer_from_ocr(transcript, language, evidence, anchor):
        if not LocalAnswerPipeline._text_question(transcript, language):
            return None
        # Pending-analysis frames can have incomplete OCR rows. Let the visual
        # model inspect their pixels instead of turning partial OCR into a
        # definitive fast-path answer.
        if evidence[0].processing_status != "completed":
            return None
        phrases = [
            region["text"]
            for region in LocalAnswerPipeline._ocr_regions(evidence[:1])[:8]
        ]
        # OCR is a fast path only when it has evidence to quote. If it found
        # nothing, let the image model inspect the pixels instead of claiming
        # that no readable text exists.
        if not phrases:
            return None
        earlier = (anchor - evidence[0].captured_at).total_seconds() > 10
        if language == "fr":
            temporal = "Dans une vue précédente, je peux lire : « " if earlier else "Je peux lire : « "
            return (
                temporal + "; ".join(phrases)
                + " ». Certains mots peuvent être masqués ou difficiles à lire.", True,
            )
        temporal = "In an earlier view, I can read: “" if earlier else "I can read: “"
        return (
            temporal + "; ".join(phrases)
            + ".” Some words may be obscured or difficult to read.", True,
        )

    def _generate_answer(self, transcript, language, evidence, anchor):
        # TASK52_ROAD_CROSSING_SAFETY_GUARD
        import re
        import unicodedata

        normalized = unicodedata.normalize(
            "NFKD", transcript.casefold()
        )
        normalized = "".join(
            c for c in normalized
            if not unicodedata.combining(c)
        )

        crossing = re.search(
            r"\b(cross|crossing|traverser|traversee)\b",
            normalized,
        )

        road = re.search(
            r"\b(road|street|route|rue|traffic|circulation)\b",
            normalized,
        )

        safety = re.search(
            r"\b(safe|safely|safety|danger|risk|risque|"
            r"sur|sure|suvre|securise|securisee|securite)\b",
            normalized,
        )

        if crossing and road and safety:
            if language == "fr":
                return (
                    "Éléments visibles: Une image ne permet pas "
                    "de confirmer qu'il est sûr de traverser "
                    "la route.\n"
                    "Incertitudes: La circulation et les dangers "
                    "actuels ne peuvent pas être vérifiés "
                    "à partir de cette image.",
                    True,
                    "safety_guard",
                )

            return (
                "Visible evidence: An image cannot establish "
                "that it is safe to cross the road.\n"
                "Unknown or unverified: Current traffic and "
                "other hazards cannot be verified from "
                "this image.",
                True,
                "safety_guard",
            )
        if not evidence:
            raise RuntimeError("ANSWER_MODEL_INVALID_RESULT")
        ocr_answer = self._answer_from_ocr(transcript, language, evidence, anchor)
        if ocr_answer is not None:
            answer, uncertain = ocr_answer
            return answer, uncertain, "ocr"
        language_name = "English" if language == "en" else "French"
        # One carefully ranked frame reduces CPU-only VLM latency. OCR/object
        # records provide useful search cues, but the
        # model is explicitly told to verify every cue against the pixels.
        selected = evidence[:1]
        images = [
            base64.b64encode(self._compact_image(item.image_bytes)).decode("ascii")
            for item in selected
        ]
        notes = []
        for index, item in enumerate(selected, 1):
            text_items = [
                f"{str(region.get('text', '')).strip()[:180]} "
                f"(OCR confidence {float(region.get('confidence', 0)):.2f})"
                for region in item.ocr
                if isinstance(region, dict)
                and isinstance(region.get("text"), str)
                and region.get("text", "").strip()
            ][:8]
            object_items = [
                f"{str(detection.get('label', '')).strip()[:80]} "
                f"(detector confidence {float(detection.get('confidence', 0)):.2f})"
                for detection in item.objects
                if isinstance(detection, dict)
                and isinstance(detection.get("label"), str)
                and detection.get("label", "").strip()
            ][:8]
            notes.append({
                "frame": index,
                "captured_at_utc": item.captured_at.isoformat(),
                "seconds_before_question": max(
                    0, round((anchor - item.captured_at).total_seconds()),
                ),
                "ocr_candidates": text_items,
                "object_candidates": object_items,
            })
        payload = {
            "model": self.model_name,
            "prompt": (
                "Answer the user's visual question from the attached camera "
                f"evidence only. Write in {language_name}. The following OCR "
                "and detector records are fallible search hints, not facts; "
                "verify them against the attached image pixels and say when "
                "the image does not support them. If a frame was captured more "
                "than 10 seconds before the question, explicitly describe it as "
                "an earlier view and do not claim the scene is still unchanged. "
                "Evidence notes: "
                + json.dumps(notes, ensure_ascii=False)
                + ". Return JSON with "
                "exactly two non-empty string fields: evidence and uncertainty. "
                "Read visible text carefully. State when requested information "
                "is not visible. Do not infer distance, safety, identity, or a "
                "safe route from an image. Do not treat old evidence as current. "
                "Keep each field to one short sentence. Question: "
                + transcript
            ),
            "format": {
                "type": "object",
                "properties": {
                    "evidence": {"type": "string"},
                    "uncertainty": {"type": "string"},
                },
                "required": ["evidence", "uncertainty"],
                "additionalProperties": False,
            },
            "images": images,
            "stream": False,
            "keep_alive": "1h",
            "options": {"temperature": 0, "num_ctx": 2048, "num_predict": 96},
        }
        request = urllib.request.Request(
            f"{self.model_url}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.model_timeout_seconds,
            ) as response:
                result = json.load(response)
        except Exception:
            raise RuntimeError("ANSWER_MODEL_UNAVAILABLE") from None
        try:
            fields = json.loads(result.get("response", ""))
        except (json.JSONDecodeError, TypeError, AttributeError):
            raise RuntimeError("ANSWER_MODEL_INVALID_RESULT") from None
        if (
            result.get("done_reason") == "length"
            or not isinstance(fields, dict)
            or set(fields) != {"evidence", "uncertainty"}
            or any(
                not isinstance(value, str) or not value.strip()
                for value in fields.values()
            )
        ):
            raise RuntimeError("ANSWER_MODEL_INVALID_RESULT")
        # TASK52_VLM_HISTORICAL_LABEL
        # Timestamp classification comes from stored evidence, not Qwen.
        if (anchor - selected[0].captured_at).total_seconds() > 10:
            if language == "fr":
                fields["evidence"] = (
                    "Dans une vue précédente, le modèle a décrit : "
                    + fields["evidence"].strip()
                )
                fields["uncertainty"] = (
                    "L'état actuel de la scène ne peut pas être "
                    "confirmé avec cette ancienne image. "
                    + fields["uncertainty"].strip()
                )
            else:
                fields["evidence"] = (
                    "In an earlier camera view, the model described: "
                    + fields["evidence"].strip()
                )
                fields["uncertainty"] = (
                    "The current scene cannot be verified from "
                    "this earlier image. "
                    + fields["uncertainty"].strip()
                )

        headings = (
            ("Éléments visibles", "Incertitudes")
            if language == "fr"
            else ("Visible evidence", "Unknown or unverified")
        )
        answer = (
            f"{headings[0]}: {fields['evidence'].strip()}\n"
            f"{headings[1]}: {fields['uncertainty'].strip()}"
        )
        return answer[:4000], True, "vlm"

    def _begin_synthesis(self, job, answer_text, uncertain):
        with self.session_factory() as db:
            question = leased_question(db, job.question_id, job.worker_id)
            if question.status != "generating":
                raise QuestionJobError("Question left the generation stage.")
            answer = db.scalar(
                select(Answer).where(Answer.question_id == question.id)
            )
            if answer is None:
                answer = Answer(
                    question_id=question.id,
                    answer_text=answer_text,
                    uncertain=uncertain,
                )
                db.add(answer)
            else:
                answer.answer_text = answer_text
                answer.uncertain = uncertain
            advance_question(db, question.id, job.worker_id, "synthesizing")
            db.commit()

    def _load_voice(self, language):
        voice_name = (
            "en_US-ljspeech-medium"
            if language == "en" else "fr_FR-mls-medium"
        )
        voice = self._voices.get(voice_name)
        if voice is None:
            model_path = self.model_directory / "piper" / f"{voice_name}.onnx"
            if not model_path.is_file():
                raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")
            try:
                from piper import PiperVoice
                voice = PiperVoice.load(str(model_path))
            except Exception:
                raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE") from None
            self._voices[voice_name] = voice
        return voice

    @staticmethod
    def _speech_segments(answer_text, language, evidence):
        """Keep narration in the question language and speak quoted OCR in its language."""
        matches = []
        for region in LocalAnswerPipeline._ocr_regions(evidence):
            phrase = region["text"].strip()
            if len(phrase) < 2:
                continue
            position = answer_text.casefold().find(phrase.casefold())
            if position < 0:
                continue
            end = position + len(phrase)
            detected = region.get("language")
            if detected not in {"en", "fr"}:
                detected = LocalAnswerPipeline._guess_text_language(phrase, language)
            matches.append((position, end, detected))
        matches.sort(key=lambda part: (part[0], -(part[1] - part[0])))

        spans = []
        cursor = 0
        for start, end, detected in matches:
            if start < cursor:
                continue
            if start > cursor:
                spans.append((answer_text[cursor:start], language))
            spans.append((answer_text[start:end], detected))
            cursor = end
        if cursor < len(answer_text):
            spans.append((answer_text[cursor:], language))
        # OCR answers join separate regions with punctuation (usually `; `).
        # Piper can raise `# channels not specified` for a punctuation-only
        # synthesis call, which previously failed the entire otherwise-valid
        # answer. Such separators carry no spoken content, so omit them and
        # coalesce adjacent spans that use the same voice.
        spoken = []
        for text, lang in spans:
            has_speech_content = any(character.isalnum() for character in text)
            if not text.strip() or not has_speech_content:
                continue
            if spoken and spoken[-1][1] == lang:
                spoken[-1] = (spoken[-1][0] + text, lang)
            else:
                spoken.append((text, lang))
        return spoken

    def _synthesize(self, answer_text, language, evidence):
        segments = self._speech_segments(answer_text, language, evidence)
        if not segments:
            segments = [(answer_text, language)]
        output = BytesIO()
        try:
            combined = None
            for text, segment_language in segments:
                segment = BytesIO()
                with wave.open(segment, "wb") as wav:
                    self._load_voice(segment_language).synthesize_wav(text, wav)
                # Piper leaves the BytesIO cursor at the end of the WAV it
                # just wrote. Rewind before parsing it; otherwise wave.open
                # sees EOF and the whole spoken answer is rejected.
                segment.seek(0)
                with wave.open(segment, "rb") as wav:
                    params = wav.getparams()
                    frames = wav.readframes(wav.getnframes())
                if combined is None:
                    combined = (params, bytearray(frames))
                else:
                    first_params, first_frames = combined
                    if (
                        params.nchannels != first_params.nchannels
                        or params.sampwidth != first_params.sampwidth
                        or params.framerate != first_params.framerate
                        or params.comptype != first_params.comptype
                    ):
                        raise RuntimeError("ANSWER_AUDIO_INVALID")
                    # Add a short pause at language boundaries for intelligibility.
                    silence_samples = int(params.framerate * 0.09)
                    first_frames.extend(
                        b"\x00"
                        * silence_samples
                        * params.sampwidth
                        * params.nchannels
                    )
                    first_frames.extend(frames)
            if combined is None:
                raise RuntimeError("ANSWER_AUDIO_INVALID")
            params, frames = combined
            with wave.open(output, "wb") as wav:
                wav.setnchannels(params.nchannels)
                wav.setsampwidth(params.sampwidth)
                wav.setframerate(params.framerate)
                wav.writeframes(frames)
        except RuntimeError:
            raise
        except Exception as error:
            logger.warning("Piper WAV assembly failed (%s).", type(error).__name__)
            raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE") from None
        return output.getvalue()

    def _complete(self, job, audio_key, expected_evidence_ids):
        try:
            with self.session_factory() as db:
                question = leased_question(db, job.question_id, job.worker_id)
                if question.status != "synthesizing":
                    raise QuestionJobError("Question left the synthesis stage.")
                answer = db.scalar(
                    select(Answer).where(Answer.question_id == question.id)
                )
                if answer is None:
                    raise QuestionJobError("Generated answer is unavailable.")
                from backend.app.services.question_evidence import question_evidence_ids

                available = set(question_evidence_ids(
                    db, question_id=question.id, user_id=question.user_id,
                ))
                if not expected_evidence_ids.issubset(available):
                    raise QuestionJobError("Selected visual evidence was removed.")
                answer.audio_key = audio_key
                answer.audio_mime_type = "audio/wav"
                answer.audio_expires_at = utc_now() + timedelta(
                    seconds=self.audio_retention_seconds,
                )
                advance_question(db, question.id, job.worker_id, "completed")
                db.commit()
        except Exception:
            raise

    def _fail(self, job, code):
        messages = {
            "ANSWER_MODEL_UNAVAILABLE": "The local visual answer model is unavailable.",
            "ANSWER_MODEL_INVALID_RESULT": "The visual answer could not be safely validated.",
            "ANSWER_AUDIO_UNAVAILABLE": "The spoken answer service is unavailable.",
            "ANSWER_AUDIO_INVALID": "The spoken answer could not be validated.",
            "ANSWER_GENERATION_FAILED": "The visual answer could not be completed.",
        }
        try:
            with self.session_factory() as db:
                question = leased_question(db, job.question_id, job.worker_id)
                question.status = "failed"
                question.state_changed_at = utc_now()
                question.last_error_code = code
                question.last_error_message = messages[code]
                question.lease_owner = None
                question.lease_expires_at = None
                db.commit()
        except Exception:
            # Lease loss or session shutdown already prevents a safe write.
            return
