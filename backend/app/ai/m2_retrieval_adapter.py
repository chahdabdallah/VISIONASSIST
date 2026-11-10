"""Authorized bridge from question orchestration to saved Member 2 frames."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import case, select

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

            service = MultimediaRetrievalService()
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

    def _retrieve(self, request: RetrievalRequest) -> tuple[VisualEvidence, ...]:
        from vision.retrieval.retrieval_service import TimeWindow

        Frame, OCR, Obj, _ = self.service._orm()
        window = TimeWindow(request.start, request.end)
        now = self.clock().astimezone(timezone.utc)
        if request.kind.value == "current_view":
            # Temporal search intentionally returns only completed frames.
            # Current-view answers instead start from the newest persisted
            # camera images, even while OCR/object inference is still running.
            with self.service.session_factory() as db:
                rows = list(db.scalars(
                    select(Frame).where(
                        Frame.session_id == request.session_id,
                        Frame.captured_at <= request.end,
                        Frame.captured_at >= request.start,
                    ).order_by(
                        # Preserve the fast OCR/object-backed answer path when
                        # an analyzed frame is available. Pending raw captures
                        # remain eligible, but act as fallback evidence.
                        case(
                            (Frame.processing_status == "completed", 0),
                            else_=1,
                        ),
                        Frame.captured_at.desc(), Frame.frame_id.desc(),
                    ).limit(request.top_k)
                ))
                return self._from_frames(
                    db, rows, OCR, Obj, now=now,
                    score=max(request.minimum_score, 0.9),
                )

        try:
            candidates = self.service.search_hybrid(
                request.session_id,
                request.transcript,
                time_window=window,
                limit=request.top_k,
            )
        except Exception:
            # Semantic model startup/failure must not suppress independent OCR
            # and object indexes. All queries remain session/time scoped.
            pool = min(max(request.top_k * 5, 5), 50)
            lexical = self.service.search_by_keyword(
                request.session_id, request.transcript, pool, window,
            )
            labels = [
                part.strip(".,?!:;()[]{}").casefold()
                for part in request.transcript.split()
            ]
            labels = [label for label in labels if len(label) > 1][:12]
            try:
                objects = self.service.search_by_objects(
                    request.session_id, labels, pool, window,
                ) if labels else ()
            except Exception:
                objects = ()
            merged = {}
            for result in (*lexical, *objects):
                previous = merged.get(result.frame_id)
                if previous is None or result.retrieval_score > previous.retrieval_score:
                    merged[result.frame_id] = result
            candidates = tuple(sorted(
                merged.values(),
                key=lambda item: (
                    -item.retrieval_score,
                    -item.captured_at.timestamp(),
                    str(item.frame_id),
                ),
            )[:request.top_k])

        candidate_ids = [item.frame_id for item in candidates]
        with self.service.session_factory() as db:
            completed_rows = list(db.scalars(
                select(Frame).where(
                    Frame.session_id == request.session_id,
                    Frame.frame_id.in_(candidate_ids),
                    Frame.processing_status == "completed",
                )
            )) if candidate_ids else []

            # Keep the image available to visual reasoning even if its OCR or
            # detector job is still queued. RECENT/HISTORY intents carry an
            # explicit, bounded time window; this fallback never escapes it.
            pending_rows = list(db.scalars(
                select(Frame).where(
                    Frame.session_id == request.session_id,
                    Frame.processing_status != "completed",
                    Frame.captured_at <= request.anchor,
                    *([Frame.captured_at >= request.start] if request.start else []),
                    *([Frame.captured_at <= request.end] if request.end else []),
                ).order_by(
                    Frame.captured_at.desc(), Frame.frame_id.desc(),
                ).limit(request.top_k)
            ))
            ordered_rows = {row.frame_id: row for row in completed_rows}
            for row in pending_rows:
                ordered_rows.setdefault(row.frame_id, row)

            candidate_map = {item.frame_id: item for item in candidates}
            ordered = sorted(
                ordered_rows.values(),
                key=lambda row: (
                    0 if row.frame_id in candidate_map else 1,
                    -candidate_map[row.frame_id].retrieval_score
                    if row.frame_id in candidate_map else 0,
                    -row.captured_at.timestamp(),
                    str(row.frame_id),
                ),
            )[:request.top_k]
            result = []
            for row in ordered:
                candidate = candidate_map.get(row.frame_id)
                signals = set(candidate.match_signals) if candidate else set()
                score = (
                    0.8 if signals & {"ocr", "object"}
                    else 0.6 if candidate else max(request.minimum_score, 0.55)
                )
                score = max(request.minimum_score, score)
                evidence = self._from_frames(
                    db, [row], OCR, Obj, now=now, score=score,
                    candidate=candidate,
                )
                result.extend(evidence)
            return tuple(result)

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
