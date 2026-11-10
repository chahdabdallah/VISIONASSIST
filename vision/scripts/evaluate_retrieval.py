"""Evaluate 40 labeled keyword/object/negative queries on synthetic-eval rows."""
from __future__ import annotations
import statistics, time
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from vision.retrieval.retrieval_service import MultimediaRetrievalService
from uuid import UUID

SESSION = UUID("0d3a3ecf-9c3d-46fb-aed0-15a938ad0d09")

def main():
    cfg=dotenv_values(Path.cwd()/".env"); import os; os.environ["DATABASE_URL"]=cfg["TEST_DATABASE_URL"]
    engine=create_engine(cfg["TEST_DATABASE_URL"])
    with engine.connect() as c:
        rows=c.execute(text("select vf.frame_id, coalesce(o.normalized_text,''), ob.label from visual_frames vf left join frame_ocr o on o.frame_id=vf.frame_id left join frame_objects ob on ob.frame_id=vf.frame_id where vf.image_path like 'synthetic-eval/%'" )).all()
    truth={"room":set(),"library":set(),"bottle":set()}
    for fid,ocr,label in rows:
        if ocr=='room 204': truth['room'].add(fid)
        if ocr=='bibliothèque': truth['library'].add(fid)
        if label=='bottle': truth['bottle'].add(fid)
    service=MultimediaRetrievalService(); cases=[('keyword','Room 204','room')]*10+[('keyword','Bibliothèque','library')]*10+[('object','bottle','bottle')]*10+[('keyword','red bicycle',None)]*10
    p1=[]; p5=[]; r5=[]; rr=[]; negatives=[]; lat=[]
    for kind,q,label in cases:
        start=time.perf_counter(); result=service.search_by_objects(SESSION,[q],5) if kind=='object' else service.search_by_keyword(SESSION,q,5); lat.append((time.perf_counter()-start)*1000); ids=[x.frame_id for x in result]
        if label is None: negatives.append(not ids); continue
        relevant=truth[label]; hits=[x for x in ids if x in relevant]; p1.append(float(bool(ids and ids[0] in relevant))); p5.append(len(hits)/5); r5.append(len(hits)/len(relevant)); rr.append(1/(next((i for i,x in enumerate(ids,1) if x in relevant),9999)))
    print({"queries":len(cases),"precision_at_1":sum(p1)/len(p1),"precision_at_5":sum(p5)/len(p5),"recall_at_5":sum(r5)/len(r5),"mrr":sum(rr)/len(rr),"negative_accuracy":sum(negatives)/len(negatives),"median_ms":statistics.median(lat),"p95_ms":sorted(lat)[int(.95*len(lat))-1]})
if __name__=='__main__': main()
