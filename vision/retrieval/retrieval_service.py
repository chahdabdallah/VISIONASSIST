"""Session-scoped temporal, keyword, object, semantic and hybrid retrieval."""
from __future__ import annotations

import base64, binascii, json, time, unicodedata
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Iterable, Sequence
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from vision.interfaces import RetrievalService

DEFAULT_LIMIT, MAX_LIMIT, RRF_K = 5, 50, 60


class RetrievalValidationError(ValueError): pass


@dataclass(frozen=True)
class TimeWindow:
    start: datetime | None = None
    end: datetime | None = None
    def __post_init__(self):
        for value in (self.start, self.end):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise RetrievalValidationError("Time filters must be timezone-aware UTC datetimes")
        if self.start and self.end and self.start > self.end: raise RetrievalValidationError("Time range start must not be after end")


@dataclass(frozen=True)
class RetrievalEvidence:
    frame_id: UUID; session_id: UUID; captured_at: datetime
    ocr_regions: tuple[dict, ...]; objects: tuple[dict, ...]; image_ref: str
    retrieval_score: float; match_signals: tuple[str, ...]; processing_status: str
    weak_evidence: bool = False


@dataclass(frozen=True)
class RetrievalPage:
    items: tuple[RetrievalEvidence, ...]; next_cursor: str | None; duration_ms: float


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None: raise RetrievalValidationError("Timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)
def _session(value):
    if not isinstance(value, UUID): raise RetrievalValidationError("session_id must be a UUID")
def _limit(value):
    if not isinstance(value, int) or not 1 <= value <= MAX_LIMIT: raise RetrievalValidationError(f"limit must be 1..{MAX_LIMIT}")
    return value
def _query(value):
    if not isinstance(value, str): raise RetrievalValidationError("query must be text")
    value = " ".join(unicodedata.normalize("NFC", value).split())
    if not value or len(value) > 500: raise RetrievalValidationError("query must be 1..500 characters")
    return value
def _like(value): return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def encode_cursor(session_id, moment, frame_id, window):
    payload={"v":1,"session":str(session_id),"time":_utc(moment).isoformat(),"id":str(frame_id),"start":_utc(window.start).isoformat() if window.start else None,"end":_utc(window.end).isoformat() if window.end else None}
    return base64.urlsafe_b64encode(json.dumps(payload,separators=(",",":")).encode()).decode().rstrip("=")
def decode_cursor(value, session_id, window):
    if value is None: return None
    try:
        if not value or len(value)>2048: raise ValueError
        data=json.loads(base64.b64decode(value+"="*(-len(value)%4),altchars=b"-_",validate=True))
        if set(data)!={"v","session","time","id","start","end"} or data["v"]!=1 or data["session"]!=str(session_id): raise ValueError
        if data["start"] != (_utc(window.start).isoformat() if window.start else None) or data["end"] != (_utc(window.end).isoformat() if window.end else None): raise ValueError
        return _utc(datetime.fromisoformat(data["time"])), UUID(data["id"])
    except (ValueError,TypeError,KeyError,AttributeError,UnicodeError,binascii.Error): raise RetrievalValidationError("Invalid retrieval cursor") from None


class MultimediaRetrievalService(RetrievalService):
    """Trusted internal service; Member 3 authorizes callers before use."""
    def __init__(self, *, session_factory=None, embedding_service=None):
        if session_factory is None:
            from vision.storage.repository import _session_factory
            session_factory = _session_factory()
        self.session_factory, self.embedding_service = session_factory, embedding_service
    def _orm(self):
        from vision.storage.repository import _orm
        return _orm()
    def _embedder(self):
        if self.embedding_service is None:
            from vision.config.settings import VisionSettings
            from vision.embeddings.embedding_service import EmbeddingModelSpec, SentenceTransformerEmbeddingService
            s=VisionSettings.from_env()
            if not s.embedding_enabled: raise RuntimeError("Semantic retrieval is not enabled")
            self.embedding_service=SentenceTransformerEmbeddingService(EmbeddingModelSpec(str(s.embedding_model_path or s.embedding_model),s.embedding_model_revision or "",device=s.embedding_device,local_files_only=s.embedding_local_files_only))
        return self.embedding_service
    @staticmethod
    def _clauses(Frame, sid, window):
        out=[Frame.session_id==sid, Frame.processing_status=="completed"]
        if window.start: out.append(Frame.captured_at>=_utc(window.start))
        if window.end: out.append(Frame.captured_at<=_utc(window.end))
        return out
    def _evidence(self, db, frames, scores, signals, weak=()):
        _, OCR, Obj, *_=self._orm(); ids=[f.frame_id for f in frames]
        if not ids: return []
        os={i:[] for i in ids}; ob={i:[] for i in ids}
        for x in db.scalars(select(OCR).where(OCR.frame_id.in_(ids)).order_by(OCR.frame_id,OCR.ocr_id)): os[x.frame_id].append({"text":x.text,"normalized_text":x.normalized_text,"confidence":x.confidence,"language":x.language,"bounding_box":x.bounding_box})
        for x in db.scalars(select(Obj).where(Obj.frame_id.in_(ids)).order_by(Obj.frame_id,Obj.detection_id)): ob[x.frame_id].append({"label":x.label,"confidence":x.confidence,"model_name":x.model_name,"bounding_box":x.bounding_box})
        return [RetrievalEvidence(f.frame_id,f.session_id,_utc(f.captured_at),tuple(os[f.frame_id]),tuple(ob[f.frame_id]),f"frame:{f.frame_id}",float(scores.get(f.frame_id,0)),tuple(sorted(signals.get(f.frame_id,set()))),f.processing_status,f.frame_id in weak) for f in frames]
    def _by_ids(self, db, sid, ids, window):
        Frame,*_=self._orm()
        return db.scalars(select(Frame).where(*self._clauses(Frame,sid,window),Frame.frame_id.in_(ids))).all() if ids else []
    def get_frame(self, frame_id, session_id):
        _session(session_id)
        if not isinstance(frame_id,UUID): raise RetrievalValidationError("frame_id must be a UUID")
        Frame,*_=self._orm()
        with self.session_factory() as db:
            f=db.scalar(select(Frame).where(*self._clauses(Frame,session_id,TimeWindow()),Frame.frame_id==frame_id)); result=self._evidence(db,[f] if f else [],{frame_id:1},{frame_id:{"frame"}})
            return result[0] if result else None
    def list_frames(self, session_id, limit=DEFAULT_LIMIT, cursor=None, filters=None):
        _session(session_id); limit=_limit(limit); window=filters or TimeWindow(); position=decode_cursor(cursor,session_id,window); Frame,*_=self._orm(); started=time.perf_counter(); clauses=self._clauses(Frame,session_id,window)
        if position:
            moment,fid=position; clauses.append(or_(Frame.captured_at<moment,and_(Frame.captured_at==moment,Frame.frame_id<fid)))
        with self.session_factory() as db:
            frames=db.scalars(select(Frame).where(*clauses).order_by(Frame.captured_at.desc(),Frame.frame_id.desc()).limit(limit+1)).all(); more=len(frames)>limit; frames=frames[:limit]; items=self._evidence(db,frames,{f.frame_id:1 for f in frames},{f.frame_id:{"timeline"} for f in frames})
        nxt=encode_cursor(session_id,frames[-1].captured_at,frames[-1].frame_id,window) if more and frames else None
        return RetrievalPage(tuple(items),nxt,(time.perf_counter()-started)*1000)
    def search_by_time(self, session_id,start_time,end_time,limit=DEFAULT_LIMIT): return self.list_frames(session_id,limit,filters=TimeWindow(start_time,end_time)).items
    def search_by_keyword(self,session_id,query,limit=DEFAULT_LIMIT,time_window=None):
        _session(session_id); limit=_limit(limit); query=_query(query); window=time_window or TimeWindow(); Frame,OCR,*_=self._orm(); needle=_like(query.casefold())
        with self.session_factory() as db:
            rows=db.execute(select(Frame.frame_id,func.max(OCR.confidence)).join(OCR,OCR.frame_id==Frame.frame_id).where(*self._clauses(Frame,session_id,window),func.lower(OCR.normalized_text).like(f"%{needle}%",escape="\\")).group_by(Frame.frame_id).order_by(func.max(OCR.confidence).desc(),Frame.frame_id.desc()).limit(limit)).all(); ids=[r[0] for r in rows]; scores={r[0]:float(r[1]) for r in rows}; got={f.frame_id:f for f in self._by_ids(db,session_id,ids,window)}
            return tuple(self._evidence(db,[got[i] for i in ids if i in got],scores,{i:{"ocr"} for i in ids}))
    def search_by_objects(self,session_id,labels,limit=DEFAULT_LIMIT,time_window=None):
        _session(session_id); limit=_limit(limit); window=time_window or TimeWindow(); labels=sorted({_query(x).casefold() for x in labels})
        if not labels: raise RetrievalValidationError("at least one object label is required")
        Frame,_,Obj,*_=self._orm()
        with self.session_factory() as db:
            rows=db.execute(select(Frame.frame_id,func.max(Obj.confidence)).join(Obj,Obj.frame_id==Frame.frame_id).where(*self._clauses(Frame,session_id,window),func.lower(Obj.label).in_(labels)).group_by(Frame.frame_id).order_by(func.max(Obj.confidence).desc(),Frame.frame_id.desc()).limit(limit)).all(); ids=[r[0] for r in rows]; scores={r[0]:float(r[1]) for r in rows}; got={f.frame_id:f for f in self._by_ids(db,session_id,ids,window)}
            return tuple(self._evidence(db,[got[i] for i in ids if i in got],scores,{i:{"object"} for i in ids}))
    def search_semantic(self,session_id,query,limit=DEFAULT_LIMIT,time_window=None):
        _session(session_id); limit=_limit(limit); query=_query(query); window=time_window or TimeWindow(); svc=self._embedder(); vector=svc.encode(query); Frame,*_=self._orm(); distance=Frame.embedding.cosine_distance(vector.tolist())
        with self.session_factory() as db:
            rows=db.execute(select(Frame,distance.label("distance")).where(*self._clauses(Frame,session_id,window),Frame.embedding.is_not(None),Frame.embedding_model==svc.model_identity,Frame.embedding_model_revision==svc.model_revision).order_by(distance,Frame.frame_id.desc()).limit(limit)).all(); frames=[r[0] for r in rows]; ids=[f.frame_id for f in frames]; scores={r[0].frame_id:1-float(r[1]) for r in rows}
            return tuple(self._evidence(db,frames,scores,{i:{"semantic"} for i in ids},set(ids)))
    def search_hybrid(self,session_id,query,time_window=None,limit=DEFAULT_LIMIT):
        _session(session_id); limit=_limit(limit); query=_query(query); window=time_window or TimeWindow(); pool=min(MAX_LIMIT,max(limit*5,DEFAULT_LIMIT)); keyword=self.search_by_keyword(session_id,query,pool,window); labels=[x for x in query.casefold().replace("?"," ").replace("."," ").split() if len(x)>1]; objects=self.search_by_objects(session_id,labels,pool,window) if labels else (); semantic=self.search_semantic(session_id,query,pool,window); scores={}; signals={}; examples={}
        for results in (keyword,objects,semantic):
            for rank,item in enumerate(results,1): scores[item.frame_id]=scores.get(item.frame_id,0)+1/(RRF_K+rank); signals.setdefault(item.frame_id,set()).update(item.match_signals); examples[item.frame_id]=item
        ordered=sorted(examples.values(),key=lambda x:(-scores[x.frame_id],-x.captured_at.timestamp(),str(x.frame_id)))[:limit]
        return tuple(replace(x,retrieval_score=scores[x.frame_id],match_signals=tuple(sorted(signals[x.frame_id])),weak_evidence=signals[x.frame_id]=={"semantic"}) for x in ordered)
    def search(self,query,session_id,limit=DEFAULT_LIMIT): return self.search_hybrid(session_id,query,limit=limit)
