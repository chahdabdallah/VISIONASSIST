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

from backend.app.ai.bounded_audio import BoundedAudioBuffer
from backend.app.ai.isolated_tts import synthesize_isolated
from backend.app.ai.runtime_limits import StageError, StagePolicy
from backend.app.core.memory import vlm_can_stay_resident, vlm_keep_alive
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
        stage_runner=None,
        fast_engine=None,
    ):
        self.session_factory = session_factory
        self.audio_store = audio_store
        self.model_directory = Path(model_directory).expanduser()
        self.model_url = model_url.rstrip("/")
        self.model_name = model_name
        self.model_timeout_seconds = model_timeout_seconds
        self.audio_retention_seconds = audio_retention_seconds
        self.stage_runner = stage_runner
        # Optional faster visual-model server (vlm_server.LlamaServerVLM);
        # without it every visual question goes to the Ollama API.
        self.fast_engine = fast_engine
        self.tts_timeout_seconds = 180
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
        stage_runner = getattr(self, "stage_runner", None)
        tts_timeout_seconds = getattr(self, "tts_timeout_seconds", 180)
        try:
            question = await asyncio.to_thread(self._read_question, job)
            generation_started = time.monotonic()
            generate = lambda: asyncio.to_thread(
                self._generate_answer,
                question["transcript"],
                question["language"],
                selection.evidence,
                question["anchor"],
            )
            model_error = []

            async def guarded_generate():
                try:
                    return await generate()
                except RuntimeError as error:
                    code = str(error)
                    if code.startswith("ANSWER_MODEL_"):
                        model_error.append(code)
                    raise
            try:
                if stage_runner is None:
                    answer_text, uncertain, answer_source = await guarded_generate()
                else:
                    answer_text, uncertain, answer_source = await stage_runner.run(
                        "vlm", guarded_generate,
                        StagePolicy(self.model_timeout_seconds),
                    )
            except StageError as error:
                if model_error:
                    failure = model_error[-1]
                else:
                    failure = (
                        "ANSWER_MODEL_UNAVAILABLE"
                        if error.code in {"timeout", "overloaded"}
                        else "ANSWER_MODEL_INVALID_RESULT"
                    )
                answer_text, uncertain, answer_source = self._recover_answer(
                    job, question, selection, failure,
                )
            except RuntimeError as error:
                # Without a stage runner the model error arrives directly.
                answer_text, uncertain, answer_source = self._recover_answer(
                    job, question, selection, str(error),
                )
            if (
                not isinstance(answer_text, str)
                or not answer_text.strip()
                or not isinstance(uncertain, bool)
            ):
                raise RuntimeError("ANSWER_MODEL_INVALID_RESULT")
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
            segments = self._speech_segments(
                answer_text, question["language"], selection.evidence,
            )
            if not segments:
                segments = [(answer_text, question["language"])]
            synthesize = lambda: synthesize_isolated(
                self.model_directory, segments,
                timeout_seconds=tts_timeout_seconds,
            )
            try:
                if stage_runner is None:
                    wav_bytes = await synthesize()
                else:
                    wav_bytes = await stage_runner.run(
                        "tts", synthesize,
                        StagePolicy(tts_timeout_seconds + 1),
                    )
            except StageError as error:
                raise RuntimeError(
                    "ANSWER_AUDIO_UNAVAILABLE"
                ) from None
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

    _FAST_SYSTEM = (
        "You help a blind person understand the attached camera image. Answer in "
        "{language}, from the image only. Detector/OCR hints may be wrong: check them "
        "against the image. Never claim something is safe, never identify people by "
        "name, and say when the requested information is not visible. Return JSON "
        "with two non-empty strings: evidence and uncertainty. "
    )
    _FAST_SHORT = "Keep each field to one short sentence."
    _FAST_DETAIL = (
        "In evidence, describe what is shown in one or two sentences: the main "
        "subject, what they wear or hold, colours, and the setting. Keep "
        "uncertainty to one short sentence."
    )

    @staticmethod
    def _compact_image(data, size=336):
        """Bound VLM visual tokens without changing the stored evidence."""
        from PIL import Image

        with Image.open(BytesIO(data)) as image:
            image = image.convert("RGB")
            # OCR questions use persisted OCR above. For the visual fallback,
            # 336px (144 Qwen2.5-VL image tokens instead of 256) keeps object
            # and scene detail while roughly halving CPU-only prompt work.
            image.thumbnail((size, size), Image.Resampling.LANCZOS)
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
        if language == "en" and re.search(
            r"\bwhat (?:does|do|did) (?:this|that|it|they|the \w+) (?:say|read)\b"
            r"|\bwhat(?: is|'s) (?:written|printed)\b|\bread (?:this|that|it)\b",
            normalized,
        ):
            return True
        if language == "fr" and re.search(
            r"\bque dit\b|\bqu'est-ce que (?:ça|ca|cela) dit\b|\bqu'est-ce qui est (?:écrit|marqué)\b"
            r"|\bc'est écrit\b|\bqu'est-ce qu'il y a d'écrit\b",
            normalized,
        ):
            return True
        if language == "en":
            return bool(
                re.search(r"\b(sign|label|poster|notice)\b", normalized)
                and re.search(r"\b(say|says|said|read|written|text|words)\b", normalized)
            )
        return bool(
            re.search(r"\b(panneau|affiche|étiquette)\b", normalized)
            and re.search(r"\b(dit|disait|lire|écrit|indique|indiquait|texte|mots)\b", normalized)
        )

    @staticmethod
    def _memory_question(transcript, language, anchor):
        """True for questions about something seen before ("I passed")."""
        from backend.app.ai.question_intent import IntentKind, interpret_question

        try:
            kind = interpret_question(transcript, language, anchor).kind
        except (TypeError, ValueError):
            return False
        return kind in {IntentKind.HISTORY, IntentKind.RECENT, IntentKind.WINDOW}

    @staticmethod
    def _fold(text):
        folded = unicodedata.normalize("NFKD", text.casefold())
        return "".join(c for c in folded if not unicodedata.combining(c))

    @staticmethod
    def _object_question(transcript, language):
        normalized = LocalAnswerPipeline._question_text(transcript)
        if language == "fr":
            return bool(re.search(
                r"\b(?:quel|quelle|quels|quelles)\s+(?:est\s+)?(?:cet?|cette|l'|le|la)?\s*(?:objet|objets|chose|choses|truc)\b|"
                r"\b(?:que vois tu|qu'est ce que tu vois|qu'est ce que c'est|c'est quoi|"
                r"qu'est ce que (?:cet?|cette) (?:objet|chose|truc)|qu'est ce que je (?:tiens|montre|pointe)|"
                r"que (?:tiens|montre) je|qu'est ce qu'il y a dans ma main)\b",
                normalized,
            ))
        return bool(re.search(
            r"\b(?:what|which)\s+(?:object|thing|item)s?\b|"
            r"\bwhat(?: is|'s) (?:this|that|it|the object|the thing)\b|"
            r"\bwhat (?:this|that) is\b|"
            r"\bwhat am i (?:holding|pointing at|pointing to|looking at|showing you|showing)\b|"
            r"\bwhat(?: is|'s| do i have) in my hands?\b|\bidentify (?:this|that|it)\b",
            normalized,
        ))

    @staticmethod
    def _question_text(transcript):
        """Fold accents/case and unify apostrophes and hyphens (Whisper
        writes "What’s", "qu'est ce que" and "qu'est-ce que" interchangeably)."""
        text = LocalAnswerPipeline._fold(transcript)
        text = text.replace("\u2019", "'").replace("\u02bc", "'").replace("`", "'")
        return re.sub(r"[-\u2010\u2011]", " ", text)

    @staticmethod
    def _detail_question(transcript, language):
        """Requests for a description, not just a name ("describe the painting")."""
        normalized = LocalAnswerPipeline._question_text(transcript)
        if language == "fr":
            return bool(re.search(
                r"\b(?:decri[st]?|decrire|description|details?|en detail|"
                r"a quoi (?:ca )?ressemble|de quelle couleur|quelle couleur|"
                r"qu'est ce qu'il y a (?:sur|dans) (?:le|la|ce|cette) (?:tableau|image|photo|affiche|peinture)|"
                r"que represente|qui est sur|que fait)\b",
                normalized,
            ))
        return bool(re.search(
            r"\b(?:describe|description|details?|in detail|tell me more|more about|"
            r"what does (?:it|this|that|the \w+) look like|what colou?r|which colou?r|"
            r"what(?: is|'s) (?:in|on) (?:the|this|that) (?:painting|picture|photo|image|poster|screen)|"
            r"what (?:does|do) (?:the|this|that) (?:painting|picture|photo|image|poster) show|"
            r"who is (?:in|on)|what is (?:he|she|it|the person) doing|wearing)\b",
            normalized,
        ))

    # Objects whose content matters more than their name: "what is this?"
    # pointed at a painting deserves a description, not just "painting".
    CONTENT_LABELS = frozenset({"painting", "picture", "poster"})

    @staticmethod
    def _shows_content(evidence):
        for detection in getattr(evidence[0], "objects", ()) or ():
            try:
                if (
                    isinstance(detection, dict)
                    and str(detection.get("label", "")).casefold() in LocalAnswerPipeline.CONTENT_LABELS
                    and float(detection.get("confidence", 0)) >= 0.5
                ):
                    return True
            except (TypeError, ValueError):
                continue
        return False

    @staticmethod
    def _scene_question(transcript, language):
        normalized = LocalAnswerPipeline._question_text(transcript)
        if language == "fr":
            return bool(re.search(
                r"\b(?:devant moi|autour de moi|que vois tu|qu'est ce que tu vois|"
                r"qu'est ce qu'il y a|decris)\b",
                normalized,
            ))
        return bool(re.search(
            r"\bwhat(?: is|'s| do you see| can you see) (?:in front of me|around me|ahead|there|here)\b|"
            r"\bwhat (?:do|can) you see\b|\bdescribe\b|\bwhat(?: is|'s) around\b",
            normalized,
        ))

    # Detector label names in French and the spoken words that refer to them.
    from backend.app.ai.labels import FRENCH_LABELS, LABEL_WORDS  # noqa: E402

    @staticmethod
    def _label_words(label):
        key = label.casefold()
        words = set(LocalAnswerPipeline.LABEL_WORDS.get(key, ()))
        words.update(re.findall(r"[a-z]+", key))
        french = LocalAnswerPipeline.FRENCH_LABELS.get(key)
        if french:
            words.update(re.findall(r"[a-z]+", LocalAnswerPipeline._fold(french)))
        return {w for w in words if len(w) > 2}

    @staticmethod
    def _when(anchor, captured_at, language):
        seconds = max(0, round((anchor - captured_at).total_seconds()))
        if seconds <= 10:
            return None
        if language == "fr":
            return (f"il y a environ {seconds} secondes" if seconds < 90
                    else f"il y a environ {round(seconds / 60)} minutes")
        return (f"about {seconds} seconds ago" if seconds < 90
                else f"about {round(seconds / 60)} minutes ago")

    @staticmethod
    def _vote_current(frames, asked, object_question):
        """Labels for "this/that/in front of me", checked across the moment.

        The question's own frame (first) decides the order; neighbouring
        frames of the same scene only confirm or reject labels, so a label
        the small detector produced once (a cup misread as "toilet") is not
        spoken unless it was confident.
        """
        current = frames[0].captured_at
        moment = [
            item for item in frames
            if abs((item.captured_at - current).total_seconds()) <= 2.0
        ]
        votes = {}
        for index, item in enumerate(moment):
            best = {}
            for detection in getattr(item, "objects", ()) or ():
                if not isinstance(detection, dict):
                    continue
                label = detection.get("label")
                try:
                    confidence = float(detection.get("confidence", 0))
                except (TypeError, ValueError):
                    continue
                if not isinstance(label, str) or not label.strip() or confidence < 0.35:
                    continue
                label = " ".join(label.split())
                key = label.casefold()
                if confidence > best.get(key, ("", 0.0))[1]:
                    best[key] = (label, confidence)
            for key, (label, confidence) in best.items():
                entry = votes.setdefault(key, {"label": label, "first": 0.0, "all": []})
                entry["all"].append(confidence)
                if index == 0:
                    entry["first"] = confidence
        count = len(moment)
        ranked = []
        for entry in votes.values():
            seen_in, strongest = len(entry["all"]), max(entry["all"])
            if count > 1 and seen_in < 2 and strongest < 0.6:
                continue                      # a one-frame, low-confidence label
            named = bool(asked & LocalAnswerPipeline._label_words(entry["label"]))
            ranked.append((entry["label"], entry["first"] or strongest * 0.9, current, named,
                           sum(entry["all"]) / count))
        ranked.sort(key=lambda entry: (not entry[3], -entry[1], -entry[4]))
        ranked = [entry[:4] for entry in ranked]
        if object_question and ranked:
            from backend.app.ai.labels import BACKGROUND_LABELS

            # The pointing hand is not "that object", and the table it
            # stands on is background: prefer the held/pointed-at object.
            objects = [entry for entry in ranked if entry[0].casefold() != "person"]
            ranked = objects or ranked
            foreground = [
                entry for entry in ranked
                if entry[3] or entry[0].casefold() not in BACKGROUND_LABELS
            ]
            ranked = foreground or ranked
            top = ranked[0][1]
            ranked = [ranked[0]] + [
                entry for entry in ranked[1:] if entry[3] or entry[1] >= 0.75 * top
            ][:1]
        return ranked

    @staticmethod
    def _answer_from_detections(transcript, language, evidence, anchor):
        """Instant answers from the detector (and OCR) records.

        Used for "what is this?", "what is in front of me?" and for any
        question naming an object the detector found ("did you see a cup?").
        Without a confident record the visual model looks at the image.
        """
        object_question = LocalAnswerPipeline._object_question(transcript, language)
        scene_question = LocalAnswerPipeline._scene_question(transcript, language)
        frames = [item for item in evidence[:3] if getattr(item, "processing_status", None) == "completed"]
        if not frames:
            return None
        asked = set(re.findall(r"[a-z']+", LocalAnswerPipeline._fold(transcript)))
        detections, seen = [], set()
        for item in frames:
            for detection in getattr(item, "objects", ()) or ():
                if not isinstance(detection, dict):
                    continue
                label = detection.get("label")
                try:
                    confidence = float(detection.get("confidence", 0))
                except (TypeError, ValueError):
                    continue
                if not isinstance(label, str) or not label.strip() or confidence < 0.35:
                    continue
                label = " ".join(label.split())
                key = label.casefold()
                if key not in seen:
                    seen.add(key)
                    named = bool(asked & LocalAnswerPipeline._label_words(label))
                    detections.append((label, confidence, item.captured_at, named))
        named = [entry for entry in detections if entry[3]]
        if not (object_question or scene_question or named):
            return None
        if object_question or scene_question:
            # "This/that/in front of me" is about the current moment. Vote
            # over the analysed frames of that moment (the retrieval sends up
            # to three within ~1.5 s) so a label the small detector produced
            # in a single frame (a cup misread as "toilet") is not spoken.
            # "What do you see in front of me?" is a scene question even
            # though "what do you see" alone also asks about an object.
            detections = LocalAnswerPipeline._vote_current(
                frames, asked, object_question and not scene_question,
            )
            named = [entry for entry in detections if entry[3]]
        texts = []
        if scene_question:
            # Only clearly read words: a scene summary must not quote noise.
            texts = [
                region["text"] for region in LocalAnswerPipeline._ocr_regions(frames[:1])
                if region.get("confidence", 0) >= 0.9
                and re.search(r"[^\W\d_]{3,}", region["text"])
            ][:3]
        if not detections and not texts:
            return None
        detections.sort(key=lambda entry: (not entry[3], -entry[1]))
        chosen = (named or detections)[:3] if named else detections[:3]
        labels = [entry[0] for entry in chosen]
        when = LocalAnswerPipeline._when(anchor, chosen[0][2], language) if chosen else None
        if when is None and chosen and LocalAnswerPipeline._memory_question(transcript, language, anchor):
            # "Did you see...?" is about the past even if it was moments ago.
            when = "il y a quelques secondes" if language == "fr" else "a few seconds ago"
        if language == "fr":
            spoken = [LocalAnswerPipeline.FRENCH_LABELS.get(label.casefold(), label) for label in labels]
            parts = []
            if spoken:
                parts.append(
                    (f"Dans une vue précédente, {when}, le détecteur a repéré : "
                     if when else "Le détecteur voit : ") + ", ".join(spoken) + "."
                )
            if texts:
                parts.append("Texte lisible : " + " ; ".join(texts) + ".")
            evidence_text = " ".join(parts)
            uncertainty = (
                "La scène a pu changer depuis." if when
                else "Cette détection ne garantit pas que tous les objets sont visibles."
            )
            headings = ("Éléments visibles", "Incertitudes")
        else:
            parts = []
            if labels:
                parts.append(
                    (f"In an earlier view, {when}, the detector found: "
                     if when else "The camera detector sees: ") + ", ".join(labels) + "."
                )
            if texts:
                parts.append("Readable text: " + "; ".join(texts) + ".")
            evidence_text = " ".join(parts)
            uncertainty = (
                "The scene may have changed since then." if when
                else "This model detection does not guarantee that every object was found."
            )
            headings = ("Visible evidence", "Unknown or unverified")
        return (
            f"{headings[0]}: {evidence_text}\n{headings[1]}: {uncertainty}",
            True,
            "detector",
        )

    @staticmethod
    def _distinct_readings(regions):
        """One reading per sign: several frames of the same sign give "EXIT",
        "EXT", "EXIT." - keep only the most confident version of each."""
        from difflib import SequenceMatcher

        def key(text):
            return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", text).casefold())

        kept = []                                  # [region], order of first appearance
        for region in regions:
            text = key(region["text"])
            if not text:
                continue
            for index, other in enumerate(kept):
                other_text = key(other["text"])
                similar = (
                    SequenceMatcher(None, text, other_text).ratio() >= 0.8
                    or (min(len(text), len(other_text)) >= 3
                        and (text in other_text or other_text in text))
                )
                if similar:
                    if region["confidence"] > other["confidence"]:
                        kept[index] = region
                    break
            else:
                kept.append(region)
        return [region["text"] for region in kept]

    CONSENSUS_SECONDS = 15.0

    @staticmethod
    def _consensus_readings(phrases, evidence):
        """Multi-frame OCR vote: repair a reading cut off or garbled in one
        frame using neighbouring frames of the same sign.

        A sign at the edge of the picture reads "CHOOL" in one frame and
        "SCHOOL" in the next; a blurred one reads "EXTT" once and "EXIT" in
        most frames. Only clearly read text (confidence >= 0.8) from frames
        taken within 15 s of the quoted one is used, and a reading is only
        replaced by a longer one that contains it (at most 3 letters more) or
        by a same-length variant that more frames agree on.
        """
        from difflib import SequenceMatcher

        def key(text):
            return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", text).casefold())

        frames = [
            item for item in list(evidence or ())[:5]
            if getattr(item, "processing_status", None) == "completed"
        ]
        if not frames or not phrases:
            return list(phrases)
        reference = getattr(frames[0], "captured_at", None)
        votes = {}                     # normalized text -> [frames, best confidence, text]
        for item in frames:
            captured = getattr(item, "captured_at", None)
            if reference is not None and captured is not None:
                try:
                    if abs((captured - reference).total_seconds()) > LocalAnswerPipeline.CONSENSUS_SECONDS:
                        continue
                except TypeError:
                    continue
            in_frame = set()
            for region in getattr(item, "ocr", ()) or ():
                if not isinstance(region, dict) or not isinstance(region.get("text"), str):
                    continue
                try:
                    confidence = float(region.get("confidence", 0))
                except (TypeError, ValueError):
                    continue
                text = " ".join(region["text"].split())
                normalized = key(text)
                if confidence < 0.8 or len(normalized) < 3 or normalized in in_frame:
                    continue
                in_frame.add(normalized)
                entry = votes.setdefault(normalized, [0, 0.0, text])
                entry[0] += 1
                if confidence > entry[1]:
                    entry[1], entry[2] = confidence, text
        repaired, seen = [], set()
        for phrase in phrases:
            own = key(phrase)
            own_votes = votes.get(own, [0])[0]
            best = None
            if len(own) >= 3:
                for other, (count, confidence, text) in votes.items():
                    if other == own:
                        continue
                    longer = own in other and 0 < len(other) - len(own) <= 3
                    variant = (
                        len(other) == len(own)
                        and count > own_votes
                        and SequenceMatcher(None, own, other).ratio() >= 0.75
                    )
                    if longer or variant:
                        rank = (count, len(other), confidence)
                        if best is None or rank > best[0]:
                            best = (rank, text)
            chosen = best[1] if best else phrase
            if key(chosen) in seen:
                continue
            seen.add(key(chosen))
            repaired.append(chosen)
        return repaired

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
                # Skip texture/noise fragments ("SY", "2%") that contain no
                # real word; quoting them as sign text misleads the user.
                if not re.search(r"[^\W\d_]{3,}|\d{2,}", text):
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
            # Common French labels often have no accents, so diacritic-only
            # detection is insufficient for mixed-language answer speech.
            "entree", "principale", "sortie", "secours", "toilettes", "porte",
            "poussez", "tirez", "interdit", "attention", "danger", "gare",
            "arret", "ouvert", "ferme", "bienvenue", "hommes", "femmes",
            "escalier", "ascenseur", "urgence", "issue", "dehors", "rue",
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
    def _answer_from_ocr(transcript, language, evidence, anchor, memory=None):
        if not LocalAnswerPipeline._text_question(transcript, language):
            return None
        if memory is None:
            memory = LocalAnswerPipeline._memory_question(transcript, language, anchor)
        # Pending-analysis frames can have incomplete OCR rows. Let the visual
        # model inspect their pixels instead of turning partial OCR into a
        # definitive fast-path answer.
        if evidence[0].processing_status != "completed":
            return None
        earlier = memory or (anchor - evidence[0].captured_at).total_seconds() > 10
        if earlier:
            # Memory question: quote the readable text of the best few
            # earlier views (e.g. the door sign and the exit sign passed).
            frames = [
                item for item in evidence[:3]
                if item.processing_status == "completed"
            ]
            # "Was there a sign that said exit?": when the best frame contains
            # the asked word, quote that sign alone, not unrelated text.
            asked = {
                word for word in re.findall(r"[^\W_]{3,}", unicodedata.normalize("NFKC", transcript).casefold())
            }
            if frames and any(
                asked & set(re.findall(r"[^\W_]{3,}", str(region.get("text", "")).casefold()))
                for region in frames[0].ocr if isinstance(region, dict)
            ):
                frames = frames[:1]
            elif not re.search(
                r"\b(signs|panneaux|all|everything|tout|tous|toutes)\b",
                LocalAnswerPipeline._question_text(transcript),
            ):
                # "What did THE sign say?" means one sign: the best (most
                # recent readable) one, not every text seen in the room.
                frames = frames[:1]
            regions = LocalAnswerPipeline._ocr_regions(frames)
            # Quote clearly read text only when there is some: "EXIT", not
            # the "EXTT"/"HEZN" misreadings of neighbouring frames.
            clear = [region for region in regions if region["confidence"] >= 0.8]
            regions = clear or regions
            ordered = []
            for frame_index in range(len(frames)):
                ordered.extend([
                    region for region in regions
                    if region["frame_index"] == frame_index
                ][:3])
            phrases = LocalAnswerPipeline._distinct_readings(ordered)[:8]
            phrases = LocalAnswerPipeline._consensus_readings(phrases, evidence)
        else:
            phrases = [
                region["text"]
                for region in LocalAnswerPipeline._ocr_regions(evidence[:1])[:8]
            ]
            phrases = LocalAnswerPipeline._consensus_readings(phrases, evidence)
        # OCR is a fast path only when it has evidence to quote. If it found
        # nothing, let the image model inspect the pixels instead of claiming
        # that no readable text exists.
        if not phrases:
            return None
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
        normalized_question = unicodedata.normalize(
            "NFKD", transcript.casefold(),
        )
        normalized_question = "".join(
            character for character in normalized_question
            if not unicodedata.combining(character)
        )
        crossing = re.search(
            r"\b(cross|crossing|traverser|traversee)\b",
            normalized_question,
        )
        road = re.search(
            r"\b(road|street|route|rue|traffic|circulation)\b",
            normalized_question,
        )
        safety = re.search(
            r"\b(safe|safely|safety|danger|risk|risque|sur|sure|suvre|"
            r"securise|securisee|securite)\b",
            normalized_question,
        )
        if crossing and road and safety:
            if language == "fr":
                return (
                    "Éléments visibles: Une image ne permet pas de confirmer "
                    "qu'il est sûr de traverser la route.\n"
                    "Incertitudes: La circulation et les dangers actuels ne "
                    "peuvent pas être vérifiés à partir de cette image.",
                    True,
                    "safety_guard",
                )
            return (
                "Visible evidence: An image cannot establish that it is safe "
                "to cross the road.\n"
                "Unknown or unverified: Current traffic and other hazards "
                "cannot be verified from this image.",
                True,
                "safety_guard",
            )
        if not evidence:
            raise RuntimeError("ANSWER_MODEL_INVALID_RESULT")
        # Retrieval may have handed over a frame that was still waiting for
        # OCR/detection. Its analysis usually lands seconds later (the worker
        # analyses the question's frame first): use it instead of sending
        # a stale snapshot to the slow visual model.
        evidence = self._refresh_evidence(evidence)
        # Reading questions are answered from OCR first, everything else from
        # the detector first; both are instant. The visual model is the
        # fallback when neither record answers the question.
        ocr_first = self._text_question(transcript, language)
        detail = self._detail_question(transcript, language) and not ocr_first
        fallback = None
        for source in (("ocr", "detector") if ocr_first else ("detector", "ocr")):
            if source == "ocr":
                ocr_answer = self._answer_from_ocr(transcript, language, evidence, anchor)
                if ocr_answer is not None:
                    answer, uncertain = ocr_answer
                    if detail:
                        fallback = fallback or (answer, uncertain, "ocr")
                        continue
                    return answer, uncertain, "ocr"
            else:
                detection_answer = self._answer_from_detections(
                    transcript, language, evidence, anchor,
                )
                if detection_answer is not None:
                    looking_at_art = (
                        (self._object_question(transcript, language)
                         or self._scene_question(transcript, language))
                        and self._shows_content(evidence)
                    )
                    if detail or looking_at_art:
                        # Describe it with the visual model; the instant
                        # answer is kept in case that model fails.
                        detail = True
                        fallback = fallback or detection_answer
                        continue
                    return detection_answer
        try:
            return self._visual_model_answer(transcript, language, evidence, anchor, detail)
        except RuntimeError:
            if fallback is not None:
                logger.warning("Visual model failed; answering from the instant records.")
                return fallback
            raise

    RECOVERABLE_MODEL_ERRORS = frozenset({
        "ANSWER_MODEL_INVALID_RESULT", "ANSWER_MODEL_UNAVAILABLE",
    })

    def _recover_answer(self, job, question, selection, failure):
        """Never fail a question just because the visual model failed.

        Called only after the visual model (with its own retry) failed or
        timed out. The model's invalid output is never spoken; instead the
        user hears what the detector and OCR verified for this view, or a
        clear request to try again. Other errors still fail the question.
        """
        if failure not in self.RECOVERABLE_MODEL_ERRORS:
            raise RuntimeError(failure)
        answer, uncertain = self._safe_answer(question.get("language"), selection.evidence)
        logger.warning(
            "Question %s: visual model failed (%s); answered from verified records instead.",
            getattr(job, "question_id", "?"), failure,
        )
        return answer, uncertain, "fallback"

    @staticmethod
    def _safe_answer(language, evidence):
        french = language == "fr"
        labels, seen = [], set()
        frames = [
            item for item in list(evidence or ())[:3]
            if getattr(item, "processing_status", None) == "completed"
        ]
        for item in frames:
            for detection in getattr(item, "objects", ()) or ():
                try:
                    label = str(detection.get("label", "")).strip()
                    confident = float(detection.get("confidence", 0)) >= 0.5
                except (AttributeError, TypeError, ValueError):
                    continue
                if label and confident and label.casefold() not in seen:
                    seen.add(label.casefold())
                    labels.append(
                        LocalAnswerPipeline.FRENCH_LABELS.get(label.casefold(), label)
                        if french else label
                    )
        try:
            regions = [
                region for region in LocalAnswerPipeline._ocr_regions(frames[:1])
                if region["confidence"] >= 0.8
            ]
            texts = LocalAnswerPipeline._distinct_readings(regions)[:3]
        except Exception:
            texts = []
        parts = []
        if french:
            if labels:
                parts.append("Le détecteur voit : " + ", ".join(labels[:4]) + ".")
            if texts:
                parts.append("Texte lisible : " + " ; ".join(texts) + ".")
            evidence_text = (
                "Je n'ai pas pu produire une description complète. " + " ".join(parts)
                if parts else
                "Je n'ai pas pu obtenir une réponse claire à partir de cette vue."
            )
            return (
                "Éléments visibles: " + evidence_text + "\n"
                "Incertitudes: Réessayez en tenant la caméra immobile.", True,
            )
        if labels:
            parts.append("The camera detector sees: " + ", ".join(labels[:4]) + ".")
        if texts:
            parts.append("Readable text: " + "; ".join(texts) + ".")
        evidence_text = (
            "I could not produce a full description. " + " ".join(parts)
            if parts else
            "I could not get a clear answer from this view."
        )
        return (
            "Visible evidence: " + evidence_text + "\n"
            "Unknown or unverified: Please try again, holding the camera steady.", True,
        )

    REFRESH_WAIT_SECONDS = 20.0

    def _refresh_evidence(self, evidence, wait_seconds=None):
        """Re-read OCR/objects of evidence frames that were not analysed yet."""
        factory = getattr(self, "session_factory", None)
        pending = [
            item for item in evidence[:3]
            if getattr(item, "processing_status", "completed") in {"pending", "processing"}
        ]
        if factory is None or not pending:
            return evidence
        from dataclasses import replace

        from sqlalchemy import select

        from vision.storage.orm_models import FrameOCR, FrameObject, VisualFrame

        wait = self.REFRESH_WAIT_SECONDS if wait_seconds is None else wait_seconds
        deadline = time.monotonic() + wait
        ids = [item.frame_id for item in pending]
        while True:
            try:
                with factory() as db:
                    rows = {
                        row.frame_id: row for row in db.scalars(
                            select(VisualFrame).where(VisualFrame.frame_id.in_(ids))
                        )
                    }
                    done = [
                        frame_id for frame_id, row in rows.items()
                        if row.processing_status in {"completed", "failed"}
                    ]
                    first_done = evidence[0].frame_id not in ids or evidence[0].frame_id in done
                    if first_done or time.monotonic() >= deadline:
                        ocr = {frame_id: [] for frame_id in done}
                        objects = {frame_id: [] for frame_id in done}
                        if done:
                            for item in db.scalars(select(FrameOCR).where(FrameOCR.frame_id.in_(done))):
                                ocr[item.frame_id].append({
                                    "text": item.text, "normalized_text": item.normalized_text,
                                    "confidence": item.confidence, "language": item.language,
                                    "bounding_box": item.bounding_box,
                                })
                            for item in db.scalars(select(FrameObject).where(FrameObject.frame_id.in_(done))):
                                objects[item.frame_id].append({
                                    "label": item.label, "confidence": item.confidence,
                                    "model_name": item.model_name, "bounding_box": item.bounding_box,
                                })
                        break
            except Exception:
                return evidence
            time.sleep(0.5)
        refreshed = []
        for item in evidence:
            if item.frame_id in done:
                row = rows[item.frame_id]
                item = replace(
                    item, processing_status=row.processing_status,
                    processed_at=row.processed_at,
                    ocr=tuple(ocr[item.frame_id]), objects=tuple(objects[item.frame_id]),
                )
            refreshed.append(item)
        if done:
            logger.info("Evidence analysis arrived after retrieval for %d frame(s).", len(done))
        return tuple(refreshed)

    def _visual_model_answer(self, transcript, language, evidence, anchor, detail=False):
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
            "keep_alive": vlm_keep_alive(),
            "options": {"temperature": 0, "num_ctx": 2048, "num_predict": 120},
        }
        if detail:
            payload["prompt"] = payload["prompt"].replace(
                "Keep each field to one short sentence.",
                "In evidence, describe what is shown in one or two sentences: the "
                "main subject, what they wear or hold, colours, and the setting. "
                "Keep uncertainty to one short sentence.",
            )
            payload["options"] = dict(payload["options"], num_predict=170)
        schema = payload["format"]
        engine = getattr(self, "fast_engine", None)
        if engine is not None and getattr(engine, "disabled_reason", None):
            engine = None
        fast_image = (
            base64.b64encode(self._compact_image(selected[0].image_bytes, size=448)).decode("ascii")
            if engine is not None else None
        )
        fields = None
        for attempt in range(2):
            if attempt:
                # One retry with more room: a small CPU model occasionally
                # runs out of tokens or drops a field.
                payload["options"] = dict(payload["options"], num_predict=240)
            if engine is not None:
                try:
                    result = engine.generate(
                        model_name=self.model_name,
                        system=self._FAST_SYSTEM.format(language=language_name) + (
                            self._FAST_DETAIL if detail else self._FAST_SHORT
                        ),
                        question=(
                            "Detector/OCR hints (fallible): "
                            + json.dumps(notes, ensure_ascii=False)
                            + "\nQuestion: " + transcript
                        ),
                        image_base64=fast_image,
                        schema=schema,
                        max_tokens=payload["options"]["num_predict"],
                        timeout=self.model_timeout_seconds,
                        keep_seconds=None if vlm_can_stay_resident() else 45.0,
                    )
                    fields = self._parse_model_fields(result, language)
                    if fields is not None:
                        break
                    logger.warning("Fast visual model reply was incomplete (attempt %d).", attempt + 1)
                    continue
                except Exception as exc:
                    logger.warning("Fast visual model unavailable, using Ollama: %s", exc)
                    engine = None
            request = urllib.request.Request(
                f"{self.model_url}/api/generate",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(
                    request, timeout=self.model_timeout_seconds,
                ) as response:
                    raw_result = response.read(256 * 1024 + 1)
                if len(raw_result) > 256 * 1024:
                    raise RuntimeError("ANSWER_MODEL_INVALID_RESULT")
                result = json.loads(raw_result)
            except RuntimeError:
                raise
            except Exception:
                raise RuntimeError("ANSWER_MODEL_UNAVAILABLE") from None
            fields = self._parse_model_fields(result, language)
            if fields is not None:
                break
            logger.warning("Visual model reply was incomplete (attempt %d).", attempt + 1)
        if fields is None:
            raise RuntimeError("ANSWER_MODEL_INVALID_RESULT")
        if (
            self._object_question(transcript, language)
            and re.fullmatch(r"[\d\s.,:;!?-]+", fields["evidence"].strip())
        ):
            fields["evidence"] = (
                "Je ne peux pas identifier l'objet à partir de cette image."
                if language == "fr" else
                "I cannot identify the object from this image."
            )
            fields["uncertainty"] = (
                "Aucune détection d'objet fiable ne confirme ce résultat."
                if language == "fr" else
                "No reliable object detection confirms this result."
            )
        # Apply temporal wording from the trusted capture timestamp, not from
        # model output. Historical frames must never be presented as current.
        if (anchor - selected[0].captured_at).total_seconds() > 10:
            if language == "fr":
                fields["evidence"] = (
                    "Dans une vue précédente, le modèle a décrit : "
                    + fields["evidence"].strip()
                )
                fields["uncertainty"] = (
                    "L'état actuel de la scène ne peut pas être confirmé avec "
                    "cette ancienne image. "
                    + fields["uncertainty"].strip()
                )
            else:
                fields["evidence"] = (
                    "In an earlier camera view, the model described: "
                    + fields["evidence"].strip()
                )
                fields["uncertainty"] = (
                    "The current scene cannot be verified from this earlier "
                    "image. "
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

    def warm_up_model(self):
        """Load the visual model into memory (with its image encoder)."""
        from io import BytesIO

        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (64, 64), (128, 128, 128)).save(buffer, format="JPEG")
        payload = {
            "model": self.model_name, "prompt": "Reply with OK.",
            "images": [base64.b64encode(buffer.getvalue()).decode("ascii")],
            "stream": False, "keep_alive": "1h",
            "options": {"temperature": 0, "num_ctx": 2048, "num_predict": 2},
        }
        request = urllib.request.Request(
            f"{self.model_url}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=600) as response:
            response.read(64 * 1024)

    @staticmethod
    def _parse_model_fields(result, language):
        """Validate the model reply: both fields present, nothing truncated.

        Both ``evidence`` and a non-empty ``uncertainty`` are required (the
        answer must say what is not known) and a reply cut off by the token
        limit is rejected. Extra keys are ignored.
        """
        if not isinstance(result, dict) or result.get("done_reason") == "length":
            return None
        try:
            fields = json.loads(result.get("response", ""))
        except (json.JSONDecodeError, TypeError):
            return None
        if not isinstance(fields, dict):
            return None
        evidence, uncertainty = fields.get("evidence"), fields.get("uncertainty")
        if not all(isinstance(value, str) and value.strip() for value in (evidence, uncertainty)):
            return None
        return {"evidence": " ".join(evidence.split())[:600],
                "uncertainty": " ".join(uncertainty.split())[:400]}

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

    # fr_FR-mls-medium is trained on noisy multi-speaker audiobooks and slurs
    # many words ("hhhww"); siwis is a clean single-speaker French voice.
    VOICES = {
        "en": ("en_US-ljspeech-medium",),
        "fr": ("fr_FR-siwis-medium", "fr_FR-upmc-medium", "fr_FR-mls-medium"),
    }

    def _voice_path(self, language):
        for name in self.VOICES["en" if language == "en" else "fr"]:
            path = self.model_directory / "piper" / f"{name}.onnx"
            if path.is_file():
                return name, path
        return None, None

    def _load_voice(self, language):
        voice_name, model_path = self._voice_path(language)
        if voice_name is None:
            raise RuntimeError("ANSWER_AUDIO_UNAVAILABLE")
        voice = self._voices.get(voice_name)
        if voice is None:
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
        separator = ""
        for text, lang in spans:
            has_speech_content = any(character.isalnum() for character in text)
            if not text.strip() or not has_speech_content:
                # Never synthesised on its own, but kept between the words it
                # separates: dropping "; " glued "DEPUIS" and "QUAND" into
                # "DEPUISQUAND", so the silent French "s" was pronounced.
                separator += text
                continue
            if spoken and spoken[-1][1] == lang:
                spoken[-1] = (spoken[-1][0] + separator + text, lang)
            else:
                spoken.append((text, lang))
            separator = ""
        return spoken

    def _synthesize(self, answer_text, language, evidence):
        segments = self._speech_segments(answer_text, language, evidence)
        if not segments:
            segments = [(answer_text, language)]
        output = BoundedAudioBuffer()
        try:
            combined = None
            for text, segment_language in segments:
                segment = BoundedAudioBuffer()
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
                    silence = (
                        silence_samples * params.sampwidth * params.nchannels
                    )
                    if len(first_frames) + silence + len(frames) > 10 * 1024 * 1024:
                        raise RuntimeError("ANSWER_AUDIO_INVALID")
                    first_frames.extend(b"\x00" * silence)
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
