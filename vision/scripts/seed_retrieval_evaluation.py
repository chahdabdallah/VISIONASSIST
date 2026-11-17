"""Create 500 clearly labeled synthetic retrieval observations in a test session."""
from __future__ import annotations
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import numpy as np
from sqlalchemy import select
from vision.storage.repository import _orm, _session_factory
from vision.embeddings.embedding_service import EmbeddingModelSpec, SentenceTransformerEmbeddingService

def seed(session_id: UUID, count: int = 500):
    Frame, OCR, Obj, *_ = _orm(); factory = _session_factory()
    with factory() as db:
        existing = db.scalar(select(Frame.frame_id).where(Frame.session_id == session_id, Frame.image_path.like("synthetic-eval/%")).limit(1))
        if existing: return []
        now = datetime.now(timezone.utc); rows=[]; texts=[]
        categories=[("Room 204", "door"), ("Bibliothèque", "book"), ("EXIT", "door"), ("", "bottle"), ("", "chair")]
        for index in range(count):
            text,label=categories[index % len(categories)]; frame_id=uuid4(); rows.append((frame_id,text,label)); texts.append((f"OCR: {text}\n" if text else "")+f"Objects: {label}")
            db.add(Frame(frame_id=frame_id,session_id=session_id,captured_at=now+timedelta(seconds=index),received_at=now+timedelta(seconds=index),image_path=f"synthetic-eval/{frame_id}.jpg",width=32,height=32,processing_status="completed"))
            if text: db.add(OCR(ocr_id=uuid4(),frame_id=frame_id,text=text,normalized_text=text.casefold(),language="fr" if text=="Bibliothèque" else "en",confidence=.99,bounding_box=[0,0,10,10]))
            db.add(Obj(detection_id=uuid4(),frame_id=frame_id,label=label,confidence=.99,bounding_box=[0,0,10,10],model_name="synthetic-eval"))
        db.flush()
        spec=EmbeddingModelSpec("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2","e8f8c211226b894fcb81acc59f3b34ba3efd5f42")
        vectors=SentenceTransformerEmbeddingService(spec).encode_batch(texts)
        for (frame_id,_,_), result in zip(rows,vectors):
            db.get(Frame,frame_id).embedding=result.vector.tolist(); db.get(Frame,frame_id).embedding_model=spec.identifier; db.get(Frame,frame_id).embedding_model_revision=spec.revision
        db.commit(); return rows
