"""Authorized bridge from question orchestration to saved Member 2 frames."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, or_, select

from backend.app.ai.retrieval_contract import (
    RetrievalRequest,
    RetrievalUnavailable,
    VisualEvidence,
)


class M2RetrievalAdapter:
    """Read only session-owned saved images; analysis may still be in flight."""

    def __init__(self, *, service=None, image_storage_directory=None, clock=None):
        if service is None:
            from vision.retrieval.retrieval_service import MultimediaRetrievalService

            embedding_service = None
            if os.environ.get("VISION_EMBEDDING_ENABLED", "false").lower() == "true":
                try:
                    from vision.analysis.analyzer_process import search_embedding_service

                    embedding_service = search_embedding_service()
                except Exception:
                    # Keyword/object search keeps working without it.
                    embedding_service = None
            service = MultimediaRetrievalService(embedding_service=embedding_service)
        self.service = service
        self.root = Path(
            image_storage_directory
            or os.environ.get(
                "VISION_IMAGE_STORAGE_DIR",
                Path(os.environ.get("LOCALAPPDATA", Path.home()))
                / "VISIONASSIST" / "frames",
            )
        ).expanduser().resolve()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    async def retrieve(self, request: RetrievalRequest) -> tuple[VisualEvidence, ...]:
        try:
            return await asyncio.to_thread(self._retrieve, request)
        except RetrievalUnavailable:
            raise
        except Exception as error:
            raise RetrievalUnavailable("M2 retrieval is unavailable.") from error

    # A current-view answer must describe what the camera shows now. Prefer a
    # fully analysed frame captured at (or just before) the question; while
    # the vision worker is still analysing the newest frame, wait for it
    # rather than describing the previous scene. After the grace period fall
    # back to the newest analysed frame; the answer pipeline then labels it
    # as an earlier view.
    CURRENT_VIEW_FRESH_SECONDS = 4.0
    CURRENT_VIEW_GRACE_SECONDS = float(
        os.environ.get("QUESTION_CURRENT_VIEW_GRACE_SECONDS", "40")
    )

    def _retrieve(self, request: RetrievalRequest) -> tuple[VisualEvidence, ...]:
        from vision.retrieval.retrieval_service import TimeWindow

        Frame, OCR, Obj, *_ = self.service._orm()
        window = TimeWindow(request.start, request.end)
        now = self.clock().astimezone(timezone.utc)
        if request.kind.value == "current_view":
            return self._current_view(request, Frame, OCR, Obj, now)

        candidates = self._search(request, window)
        exact = any(set(item.match_signals) & {"ocr", "object"} for item in candidates)
        if (
            not exact
            and (self._content_words(request) or self._reading_without_text(request))
            and self._waiting_for_analysis(request, now)
        ):
            # The thing asked about ("exit", "cup") may be in a frame that was
            # captured while walking but is still queued for OCR/detection.
            # Wait for the worker instead of answering from unrelated frames.
            return ()
        candidate_ids = [item.frame_id for item in candidates]
        with self.service.session_factory() as db:
            rows = {
                row.frame_id: row for row in db.scalars(
                    select(Frame).where(
                        Frame.session_id == request.session_id,
                        Frame.frame_id.in_(candidate_ids),
                        Frame.processing_status == "completed",
                    )
                )
            } if candidate_ids else {}
            ordered = [rows[i] for i in candidate_ids if i in rows]
            candidate_map = {item.frame_id: item for item in candidates}
            if ordered and not exact and self._is_reading_question(request.transcript):
                # "What did the sign we just saw say?" names no searchable
                # word, and search-by-meaning only covers frames indexed so
                # far. Always consider the recent frames that contain text;
                # the ranking below puts clearly readable ones first.
                known = {row.frame_id for row in ordered}
                ordered += [
                    row for row in self._recent_observations(db, request, Frame, OCR, Obj)
                    if row.frame_id not in known
                ]
            if not ordered:
                # Nothing matched the question's words. A memory question
                # still refers to something the camera saw, so offer the most
                # recent analysed observations in the window (text-bearing
                # frames first for reading questions) instead of failing.
                ordered = self._recent_observations(db, request, Frame, OCR, Obj)
                candidate_map = {}
            ordered = self._rank_memory(db, request, ordered, candidate_map, OCR)
            ordered = self._distinct_views(ordered, request.top_k)
            result = []
            for rank, row in enumerate(ordered[:request.top_k]):
                candidate = candidate_map.get(row.frame_id)
                signals = set(candidate.match_signals) if candidate else set()
                base = (
                    0.85 if signals & {"ocr", "object"}
                    else 0.7 if candidate else 0.6
                )
                # Scores decrease with rank so the orchestrator (which sorts
                # by score, then recency) keeps this relevance order instead
                # of letting the newest frame win every tie.
                score = max(request.minimum_score, base - 0.02 * rank)
                result.extend(self._from_frames(
                    db, [row], OCR, Obj, now=now, score=score,
                    candidate=candidate,
                ))
            return tuple(result)

    @staticmethod
    def _readable_score(texts_with_confidence):
        """Rough amount of real text: words of 3+ letters or 2+ digits."""
        import re

        total = 0.0
        for text, confidence in texts_with_confidence:
            confidence = float(confidence or 0)
            if confidence < 0.8:
                continue                  # "HEZN", "EXTT": texture, not a sign
            tokens = re.findall(r"[^\W\d_]{3,}|\d{2,}", text or "")
            total += confidence * len(tokens)
        return total

    READABLE_SCORE_CAP = 2.0

    def _rank_memory(self, db, request, rows, candidate_map, OCR):
        if not rows:
            return rows
        ids = [row.frame_id for row in rows]
        texts = {frame_id: [] for frame_id in ids}
        for frame_id, text_value, confidence in db.execute(
            select(OCR.frame_id, OCR.text, OCR.confidence)
            .where(OCR.frame_id.in_(ids))
        ):
            texts[frame_id].append((text_value, confidence))
        reading = self._is_reading_question(request.transcript)
        # "The door I passed" refers to something before the question; frames
        # from the last ~2 s show the current view, not the memory. (6 s hid
        # "the sign we just saw" when the user had only just turned away.)
        recent_cutoff = request.anchor - timedelta(seconds=2)

        def key(row):
            candidate = candidate_map.get(row.frame_id)
            exact = bool(candidate and set(candidate.match_signals) & {"ocr", "object"})
            readable = self._readable_score(texts[row.frame_id])
            if reading:
                # Capped: a laptop screen or keyboard in view reads as a dozen
                # words ("Search", "Delete", "F10"...) and must not outweigh
                # the sign shown a minute later. Two words is enough to beat a
                # one-word fragment; beyond that, recency decides.
                readable = min(readable, self.READABLE_SCORE_CAP)
                # Clear text, weighted by recency (half-life 60 s): "the sign
                # we just saw" beats a sign from a minute ago, and a whole
                # receipt beats one stray misread fragment ("BOS").
                age = max(0.0, (request.anchor - row.captured_at).total_seconds())
                return (
                    0 if exact else 1,
                    1 if row.captured_at > recent_cutoff else 0,
                    -(readable * 0.5 ** (age / 60.0)),
                    -row.captured_at.timestamp(),
                    str(row.frame_id),
                )
            return (
                0 if exact else 1,
                1 if row.captured_at > recent_cutoff else 0,
                -(candidate.retrieval_score if candidate else 0.0),
                -row.captured_at.timestamp(),
                str(row.frame_id),
            )
        return sorted(rows, key=key)

    @staticmethod
    def _is_reading_question(transcript):
        import re
        import unicodedata

        folded = unicodedata.normalize("NFKD", transcript.casefold())
        folded = "".join(c for c in folded if not unicodedata.combining(c))
        return bool(re.search(
            r"\b(say|said|says|written|write|read|text|word|words|sign|signs|"
            r"dit|ecrit|ecrite|lire|texte|mot|mots|panneau|affiche)\b",
            folded,
        ))

    # Frames up to this long after the question still show what the user
    # aimed at while finishing the question (speech is uploaded on release).
    CURRENT_VIEW_AFTER_SECONDS = 15.0

    # How long a current-view question waits for OCR/objects of the frame
    # showing the scene at question time (counted from the question). The
    # vision worker analyses the newest frame first, so this is normally
    # met within 1-2 s; after it, the unanalysed frame goes to the visual
    # model instead of failing.
    CURRENT_VIEW_ANALYSIS_WAIT_SECONDS = float(
        os.environ.get("QUESTION_CURRENT_VIEW_ANALYSIS_WAIT_SECONDS", "12")
    )
    MIN_GOOD_PIXELS = 640 * 360

    # While the analysis models are still loading (first seconds of a
    # session) waiting for them is far faster than the visual model on CPU.
    CURRENT_VIEW_MODELS_LOADING_WAIT_SECONDS = float(
        os.environ.get("QUESTION_MODELS_LOADING_WAIT_SECONDS", "60")
    )

    def _worker_progress(self, session_id):
        """(saved_until, analysis_state) published by the vision worker."""
        import json

        try:
            value = (self.root / f".progress-{session_id}").read_text(encoding="ascii").strip()
            if value.startswith("{"):
                data = json.loads(value)
                moment, state = datetime.fromisoformat(data["saved_until"]), data.get("analysis")
            else:
                moment, state = datetime.fromisoformat(value), None
            return (moment if moment.utcoffset() is not None else None), state
        except (OSError, ValueError, KeyError, TypeError):
            return None, None

    def _saved_until(self, session_id):
        return self._worker_progress(session_id)[0]
    CURRENT_VIEW_MAX_AGE_SECONDS = 2.5
    CURRENT_VIEW_NEIGHBOUR_SECONDS = 1.5
    PRIORITY_REQUEST_SECONDS = 90.0

    @staticmethod
    def _same_scene(db, Obj, chosen, nearby):
        """Neighbouring frames that show the same objects as ``chosen``."""
        if not nearby:
            return []
        ids = [chosen.frame_id] + [row.frame_id for row in nearby]
        labels = {frame_id: set() for frame_id in ids}
        for item in db.scalars(select(Obj).where(Obj.frame_id.in_(ids))):
            try:
                confident = float(item.confidence) >= 0.35
            except (TypeError, ValueError):
                confident = False
            label = str(item.label or "").strip().casefold()
            if confident and label and label != "person":
                labels[item.frame_id].add(label)
        own = labels[chosen.frame_id]
        if not own:
            return []
        return [row for row in nearby if labels[row.frame_id] & own]

    def _request_priority(self, session_id, moment, now):
        """Tell the vision worker which frame a waiting question needs."""
        import json

        try:
            path = self.root / f".priority-{session_id}"
            temporary = path.with_suffix(".ptmp")
            temporary.write_text(json.dumps({
                "moment": moment.isoformat(),
                "expires": (now + timedelta(seconds=self.PRIORITY_REQUEST_SECONDS)).isoformat(),
            }), encoding="ascii")
            os.replace(temporary, path)
        except OSError:
            pass
    # Measured from the first retrieval attempt (the orchestrator stops
    # waiting for the current frame after 75 s).
    CURRENT_VIEW_ANALYSIS_POLL_SECONDS = 15.0
    CURRENT_VIEW_LOADING_POLL_SECONDS = 60.0

    def _polling_seconds(self, request, now):
        polls = self.__dict__.setdefault("_first_polled", {})
        key = (str(request.session_id), request.anchor)
        first = polls.setdefault(key, now)
        if len(polls) > 64:
            for old_key in sorted(polls, key=polls.get)[:-32]:
                polls.pop(old_key, None)
        return (now - first).total_seconds()

    def _current_view(self, request, Frame, OCR, Obj, now):
        """The frame showing the scene when the question was asked.

        ``request.end`` is the retrieval time, which can be many seconds after
        the question (speech recognition, queued questions); by then the
        camera may show a different scene, so anchor on the question instead.
        """
        anchor = request.anchor
        earliest = anchor - timedelta(seconds=self.CURRENT_VIEW_FRESH_SECONDS)
        latest = anchor + timedelta(seconds=self.CURRENT_VIEW_AFTER_SECONDS)
        waited = (now - anchor).total_seconds()
        with self.service.session_factory() as db:
            recent = list(db.scalars(
                select(Frame).where(
                    Frame.session_id == request.session_id,
                    Frame.captured_at >= earliest,
                    Frame.captured_at <= anchor,
                ).order_by(Frame.captured_at.desc(), Frame.frame_id.desc()).limit(12)
            ))
            chosen = None
            saved_until = self._saved_until(request.session_id)
            if (
                waited < self.CURRENT_VIEW_ANALYSIS_WAIT_SECONDS
                and (
                    (saved_until is not None and saved_until < anchor)
                    or (saved_until is None and recent and (
                        anchor - recent[0].captured_at
                    ).total_seconds() > self.CURRENT_VIEW_MAX_AGE_SECONDS)
                )
            ):
                # Frames from the question moment are still being saved:
                # wait rather than describe the previous scene.
                return ()
            if recent:
                newest = recent[0]
                # During connection ramp-up the phone may briefly send a
                # small frame; prefer a full-resolution one of the same
                # moment (within 2 s).
                good = [
                    row for row in recent
                    if row.width * row.height >= self.MIN_GOOD_PIXELS
                    and (newest.captured_at - row.captured_at).total_seconds() <= 2
                ]
                at_question = good[0] if good else newest
                if at_question.processing_status == "completed":
                    chosen = at_question
                else:
                    # A neighbouring analysed frame of the same moment.
                    chosen = db.scalar(
                        select(Frame).where(
                            Frame.session_id == request.session_id,
                            Frame.processing_status == "completed",
                            # Never earlier than the question's frame: the
                            # previous second may show the previous scene.
                            Frame.captured_at >= at_question.captured_at,
                            Frame.captured_at <= anchor + timedelta(seconds=2),
                            Frame.width * Frame.height >= min(
                                self.MIN_GOOD_PIXELS, at_question.width * at_question.height),
                        ).order_by(
                            func.abs(func.extract("epoch", Frame.captured_at - at_question.captured_at)),
                        ).limit(1)
                    )
                    if chosen is None:
                        # Ask the worker to analyse this moment next.
                        self._request_priority(request.session_id, at_question.captured_at, now)
                        loading = self._worker_progress(request.session_id)[1] in ("loading", "restarting")
                        limit = (
                            self.CURRENT_VIEW_MODELS_LOADING_WAIT_SECONDS if loading
                            else self.CURRENT_VIEW_ANALYSIS_WAIT_SECONDS
                        )
                        # Speech recognition on a busy laptop can deliver the
                        # question long after it was spoken, so also give the
                        # analyser time measured from when retrieval began:
                        # an instant detector/OCR answer beats minutes of VLM.
                        polled = self._polling_seconds(request, now)
                        poll_limit = (
                            self.CURRENT_VIEW_LOADING_POLL_SECONDS if loading
                            else self.CURRENT_VIEW_ANALYSIS_POLL_SECONDS
                        )
                        if waited < limit or polled < poll_limit:
                            return ()            # analysis is moments away
                        chosen = at_question     # the visual model reads the pixels
            else:
                # No frame from the question moment (camera just reconnected):
                # take the first analysed one after it.
                chosen = db.scalar(
                    select(Frame).where(
                        Frame.session_id == request.session_id,
                        Frame.processing_status == "completed",
                        Frame.captured_at > anchor,
                        Frame.captured_at <= latest,
                    ).order_by(Frame.captured_at, Frame.frame_id).limit(1)
                )
                if chosen is None:
                    if waited < self.CURRENT_VIEW_GRACE_SECONDS:
                        return ()
                    lower = request.start or anchor - timedelta(seconds=120)
                    chosen = db.scalar(
                        select(Frame).where(
                            Frame.session_id == request.session_id,
                            Frame.processing_status == "completed",
                            Frame.captured_at >= lower,
                            Frame.captured_at <= anchor,
                        ).order_by(Frame.captured_at.desc(), Frame.frame_id.desc()).limit(1)
                    )
                    if chosen is None:
                        return ()
            frames = [chosen]
            if chosen.processing_status == "completed":
                # Up to two more analysed frames of the same moment let the
                # answer vote: a cup seen in 3 frames beats a one-frame
                # "toilet" false positive. Only frames that share an object
                # with this one count, so a neighbouring frame of a different
                # scene (walking, turning) never adds its labels.
                nearby = list(db.scalars(
                    select(Frame).where(
                        Frame.session_id == request.session_id,
                        Frame.frame_id != chosen.frame_id,
                        Frame.processing_status == "completed",
                        Frame.captured_at >= chosen.captured_at - timedelta(
                            seconds=self.CURRENT_VIEW_NEIGHBOUR_SECONDS),
                        Frame.captured_at <= chosen.captured_at + timedelta(
                            seconds=self.CURRENT_VIEW_NEIGHBOUR_SECONDS),
                        Frame.captured_at <= anchor + timedelta(seconds=2),
                        Frame.width * Frame.height >= min(
                            self.MIN_GOOD_PIXELS, chosen.width * chosen.height),
                    ).order_by(
                        func.abs(func.extract("epoch", Frame.captured_at - chosen.captured_at)),
                    ).limit(4)
                ))
                frames += self._same_scene(db, Obj, chosen, nearby)[:2]
            top = max(request.minimum_score, 0.9)
            result = []
            for rank, frame in enumerate(frames):
                # Decreasing scores keep the question's frame first after
                # the orchestrator sorts by score.
                result.extend(self._from_frames(
                    db, [frame], OCR, Obj, now=now,
                    score=max(request.minimum_score, top - 0.01 * rank),
                ))
            return tuple(result)

    _STOP_WORDS = frozenset("""
    a an the this that these those it its i me my we you your what which who
    where when why how is are was were be been do does did have has had can
    could would should will there here then and or but if of on in at to from
    for with by about earlier previously before remember passed pass see saw
    seen look say said tell written write read just recently ago now any some
    something thing anything again sign signs text word words
    que quoi qui quel quelle quels quelles ce cet cette ces cela est etait
    etaient le la les un une des du de sur dans pour par avec plus tot vu dit
    ecrit tout heure panneau texte mot mots
    """.split())

    def close(self):
        """Stop the encoder process (API shutdown)."""
        client = getattr(getattr(self.service, "embedding_service", None), "analyzer_client", None)
        if client is not None:
            client.close()

    def warm_up(self):
        """Load the semantic search model once at API start-up."""
        if not self._semantic_enabled() or getattr(self.service, "embedding_service", None) is None:
            return
        self.service.embedding_service.encode("warm up")
        self._semantic_loaded = True

    INDEX_LOOKBACK_MINUTES = 60

    def index_missing_embeddings(self, limit=6):
        """Give analysed frames their "meaning" vector, newest first.

        The vision worker skips this while its analysis queue is long (on the
        demo laptop: always), so search-by-meaning had nothing to search.
        The API's encoder process is already loaded for questions; it indexes
        the frames here instead, a few at a time. Returns frames indexed.
        """
        if not self._semantic_ready():
            return 0
        embedding = self.service.embedding_service
        from sqlalchemy import or_ as _or

        from vision.storage.repository import PostgreSQLFrameRepository

        Frame, OCR, Obj, *_ = self.service._orm()
        since = self.clock().astimezone(timezone.utc) - timedelta(minutes=self.INDEX_LOOKBACK_MINUTES)
        with self.service.session_factory() as db:
            frames = list(db.execute(
                select(Frame.frame_id, Frame.session_id).where(
                    Frame.processing_status == "completed",
                    Frame.embedding.is_(None),
                    Frame.captured_at >= since,
                    _or(Frame.frame_id.in_(select(OCR.frame_id)),
                        Frame.frame_id.in_(select(Obj.frame_id))),
                ).order_by(Frame.captured_at.desc()).limit(limit)
            ).all())
            if not frames:
                return 0
            ids = [frame_id for frame_id, _ in frames]
            ocr = {frame_id: [] for frame_id in ids}
            objects = {frame_id: [] for frame_id in ids}
            for row in db.scalars(select(OCR).where(OCR.frame_id.in_(ids))):
                ocr[row.frame_id].append({"text": row.text, "bounding_box": row.bounding_box})
            for row in db.scalars(select(Obj).where(Obj.frame_id.in_(ids))):
                objects[row.frame_id].append({"label": row.label, "bounding_box": row.bounding_box})
        repository = PostgreSQLFrameRepository(session_factory=self.service.session_factory)
        indexed = 0
        for frame_id, session_id in frames:
            if embedding.index_observation(
                repository, session_id, frame_id, ocr[frame_id], objects[frame_id],
            ) is not None:
                indexed += 1
        return indexed

    def _semantic_enabled(self):
        return os.environ.get("VISION_EMBEDDING_ENABLED", "false").lower() == "true"

    def _semantic_ready(self):
        return bool(getattr(self, "_semantic_loaded", False)) or (
            getattr(self.service, "embedding_service", None) is not None
            and getattr(self.service.embedding_service, "_model", None) is not None
        )

    MEMORY_ANALYSIS_POLL_SECONDS = 20.0
    MEMORY_ANALYSIS_GRACE_SECONDS = float(
        os.environ.get("QUESTION_MEMORY_ANALYSIS_GRACE_SECONDS", "20")
    )

    def _content_words(self, request):
        import re
        import unicodedata

        folded = unicodedata.normalize("NFKD", request.transcript.casefold())
        folded = "".join(c for c in folded if not unicodedata.combining(c))
        return [w for w in re.findall(r"[a-z0-9]+", folded)
                if len(w) > 1 and w not in self._STOP_WORDS]

    def _reading_without_text(self, request):
        """A reading question ("what did the sign say?") with no clearly read
        text in the asked period yet: the sign may still be in the queue."""
        if not self._is_reading_question(request.transcript):
            return False
        Frame, OCR, *_ = self.service._orm()
        with self.service.session_factory() as db:
            rows = db.execute(
                select(OCR.text, OCR.confidence).join(Frame, Frame.frame_id == OCR.frame_id).where(
                    Frame.session_id == request.session_id,
                    Frame.processing_status == "completed",
                    Frame.captured_at <= request.anchor,
                    *([Frame.captured_at >= request.start] if request.start else []),
                    *([Frame.captured_at <= request.end] if request.end else []),
                    OCR.confidence >= 0.8,
                ).limit(200)
            ).all()
        return self._readable_score(rows) <= 0

    def _waiting_for_analysis(self, request, now):
        """Frames from the asked period still queued for analysis?"""
        # Counted from the question AND from when retrieval began: slow
        # speech recognition must not use up the whole wait before the
        # search even starts (same rule as the current view).
        if (
            (now - request.anchor).total_seconds() >= self.MEMORY_ANALYSIS_GRACE_SECONDS
            and self._polling_seconds(request, now) >= self.MEMORY_ANALYSIS_POLL_SECONDS
        ):
            return False
        Frame, *_ = self.service._orm()
        with self.service.session_factory() as db:
            return db.scalar(
                select(func.count()).select_from(Frame).where(
                    Frame.session_id == request.session_id,
                    Frame.processing_status.in_(("pending", "processing")),
                    Frame.captured_at <= request.anchor,
                    *([Frame.captured_at >= request.start] if request.start else []),
                    *([Frame.captured_at <= request.end] if request.end else []),
                )
            ) > 0

    async def should_wait(self, request) -> bool:
        """Orchestrator hint: an empty result may fill in shortly."""
        if request.kind.value == "current_view":
            return True
        now = self.clock().astimezone(timezone.utc)
        try:
            return await asyncio.to_thread(self._waiting_for_analysis, request, now)
        except Exception:
            return False

    def _search(self, request, window):
        """Session/time-scoped hybrid search with word-level fallbacks."""
        import re
        import unicodedata

        folded = unicodedata.normalize("NFKD", request.transcript.casefold())
        folded = "".join(c for c in folded if not unicodedata.combining(c))
        words = [w for w in re.findall(r"[a-z0-9]+", folded) if len(w) > 1]
        content = [w for w in words if w not in self._STOP_WORDS][:12]
        pool = min(max(request.top_k * 5, 5), 50)
        results = []
        for word in content:
            try:
                results.extend(self.service.search_by_keyword(
                    request.session_id, word, pool, window,
                ))
            except Exception:
                pass
        from backend.app.ai.labels import labels_named_in

        # "tasse", "mug" -> the detector's "cup"; plurals; plain words.
        labels = sorted(
            set(content) | {w.rstrip("s") for w in content}
            | labels_named_in(request.transcript)
        )
        if labels:
            try:
                results.extend(self.service.search_by_objects(
                    request.session_id, labels, pool, window,
                ))
            except Exception:
                pass
        if not results and self._semantic_ready():
            # Search by meaning when no word matched exactly. It is used only
            # once its model is loaded (start-up warm-up), so a question never
            # waits for a model to load.
            try:
                results.extend(self.service.search_hybrid(
                    request.session_id, request.transcript,
                    time_window=window, limit=pool,
                ))
            except Exception:
                pass
        merged = {}
        for item in results:
            previous = merged.get(item.frame_id)
            if previous is None:
                merged[item.frame_id] = item
            else:
                signals = tuple(sorted(
                    set(previous.match_signals) | set(item.match_signals)
                ))
                best = item if item.retrieval_score > previous.retrieval_score else previous
                from dataclasses import replace
                merged[item.frame_id] = replace(best, match_signals=signals)

        def rank(item):
            exact = bool(set(item.match_signals) & {"ocr", "object"})
            return (
                0 if exact else 1,
                -item.retrieval_score,
                -item.captured_at.timestamp(),
                str(item.frame_id),
            )
        return tuple(sorted(merged.values(), key=rank)[:pool])

    def _recent_observations(self, db, request, Frame, OCR, Obj):
        import re

        reading = self._is_reading_question(request.transcript)
        clauses = [
            Frame.session_id == request.session_id,
            Frame.processing_status == "completed",
            Frame.captured_at <= request.anchor,
            *([Frame.captured_at >= request.start] if request.start else []),
            *([Frame.captured_at <= request.end] if request.end else []),
        ]
        newest = select(Frame).where(*clauses).order_by(
            Frame.captured_at.desc(), Frame.frame_id.desc(),
        )
        if reading:
            # Frames with clearly read words first ("EXIT", "PHO CAPITAL"):
            # a busy scene puts fragments like "SS" or "TS" in every frame,
            # which would otherwise crowd the real sign out of this list.
            clear_text = select(OCR.frame_id).where(
                OCR.confidence >= 0.8,
                OCR.text.regexp_match(r"[[:alpha:]]{3,}|[0-9]{2,}"),
            )
            with_text = list(db.scalars(
                newest.where(Frame.frame_id.in_(clear_text)).limit(request.top_k * 6)
            )) or list(db.scalars(
                newest.where(Frame.frame_id.in_(select(OCR.frame_id)))
                .limit(request.top_k * 6)
            ))
            if with_text:
                return with_text
        informative = list(db.scalars(
            newest.where(or_(
                Frame.frame_id.in_(select(OCR.frame_id)),
                Frame.frame_id.in_(select(Obj.frame_id)),
            )).limit(request.top_k)
        ))
        if informative:
            return informative
        # Walking fast can leave recent frames saved but not yet analysed.
        # They are real camera evidence: offer the sharpest, most detailed
        # ones so the visual model can read them itself.
        unanalysed = clauses[:1] + clauses[2:]   # same window, any status
        pending = list(db.scalars(
            select(Frame).where(
                *unanalysed,
                Frame.processing_status.in_(("pending", "processing")),
            ).order_by(
                (func.coalesce(Frame.sharpness_score, 0)
                 * func.coalesce(Frame.information_score, 0)).desc(),
                Frame.captured_at.desc(),
            ).limit(request.top_k * 4)
        ))
        return pending or list(db.scalars(newest.limit(request.top_k)))

    def _distinct_views(self, rows, limit):
        """Drop near-identical frames (same view), keeping the sharpest."""
        from io import BytesIO

        try:
            from PIL import Image
        except ImportError:
            return rows[:limit]
        kept, hashes = [], []
        for row in rows:
            try:
                with Image.open(BytesIO((self.root / f"{row.frame_id}.jpg").read_bytes())) as image:
                    small = image.convert("L").resize((9, 8))
                    pixels = list(small.getdata())
                fingerprint = [
                    pixels[r * 9 + c] > pixels[r * 9 + c + 1]
                    for r in range(8) for c in range(8)
                ]
            except Exception:
                fingerprint = None
            duplicate_of = None
            if fingerprint is not None:
                for index, other in enumerate(hashes):
                    if other is not None and sum(a != b for a, b in zip(fingerprint, other)) <= 5:
                        duplicate_of = index
                        break
            if duplicate_of is None:
                kept.append(row)
                hashes.append(fingerprint)
            elif (row.sharpness_score or 0) > (kept[duplicate_of].sharpness_score or 0) * 1.3:
                kept[duplicate_of] = row          # same view, much sharper copy
            if len(kept) >= limit and duplicate_of is None and len(rows) > limit * 4:
                break
        return kept[:limit]

    def _from_frames(
        self, db, rows, OCR, Obj, *, now, score, candidate=None,
    ):
        result = []
        if not rows:
            return result
        ids = [row.frame_id for row in rows]
        ocr_by_frame = {frame_id: [] for frame_id in ids}
        objects_by_frame = {frame_id: [] for frame_id in ids}
        for item in db.scalars(
            select(OCR).where(OCR.frame_id.in_(ids)).order_by(OCR.frame_id, OCR.ocr_id)
        ):
            ocr_by_frame[item.frame_id].append({
                "text": item.text,
                "normalized_text": item.normalized_text,
                "confidence": item.confidence,
                "language": item.language,
                "bounding_box": item.bounding_box,
            })
        for item in db.scalars(
            select(Obj).where(Obj.frame_id.in_(ids)).order_by(
                Obj.frame_id, Obj.detection_id,
            )
        ):
            objects_by_frame[item.frame_id].append({
                "label": item.label,
                "confidence": item.confidence,
                "model_name": item.model_name,
                "bounding_box": item.bounding_box,
            })

        for row in rows:
            if row.processing_status not in {
                "pending", "processing", "completed", "failed",
            }:
                continue
            path = self.root / f"{row.frame_id}.jpg"
            try:
                image_bytes = path.read_bytes()
            except OSError:
                continue
            if not image_bytes:
                continue
            # Reuse M2's indexed hints when present, but never require them to
            # expose a persisted image to the local visual answer model.
            if candidate is not None and candidate.frame_id == row.frame_id:
                ocr = tuple(candidate.ocr_regions)
                objects = tuple(candidate.objects)
            else:
                ocr = tuple(ocr_by_frame[row.frame_id])
                objects = tuple(objects_by_frame[row.frame_id])
            result.append(VisualEvidence(
                frame_id=row.frame_id,
                session_id=row.session_id,
                captured_at=row.captured_at,
                processed_at=row.processed_at,
                expires_at=now + timedelta(hours=24),
                score=min(1.0, score),
                image_bytes=image_bytes,
                image_mime_type="image/jpeg",
                ocr=ocr,
                objects=objects,
                processing_status=row.processing_status,
            ))
        return result
