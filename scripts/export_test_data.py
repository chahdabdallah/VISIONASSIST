"""Read-only export of question timings and answers for the test-results report.

Writes .local/diag/test-data-export.json. It only reads the database (no
changes) and never prints passwords or tokens.
"""
import json
from pathlib import Path

import psycopg

root = Path(__file__).resolve().parents[1]
line = next(
    l for l in (root / ".env").read_text(encoding="utf-8-sig").splitlines()
    if l.startswith("TEST_DATABASE_URL=")
)
url = line.split("=", 1)[1].strip().strip('"').strip("'").replace(
    "postgresql+psycopg://", "postgresql://"
)

QUERY = """
select q.id, q.session_id, q.status, q.language, q.created_at, q.completed_at,
       q.input_duration_ms, q.transcript, q.transcription_metadata,
       q.last_error_code, a.answer_text, a.uncertain,
       (select count(*) from question_evidence e where e.question_id = q.id)
from questions q left join answers a on a.question_id = q.id
order by q.created_at
"""

with psycopg.connect(url, connect_timeout=5) as conn:
    conn.execute("set transaction read only")
    rows = conn.execute(QUERY).fetchall()
    frames = conn.execute(
        "select count(*), count(distinct session_id) from visual_frames"
    ).fetchone() if conn.execute(
        "select to_regclass('public.visual_frames')"
    ).fetchone()[0] else (None, None)
    sessions = conn.execute("select count(*) from sessions").fetchone()[0]

records = []
for (qid, sid, status, lang, created, completed, duration_ms, transcript,
     meta, error, answer, uncertain, evidence) in rows:
    meta = meta or {}
    records.append({
        "question_id": str(qid),
        "session_id": str(sid),
        "status": status,
        "language": lang,
        "created_at": created.isoformat() if created else None,
        "completed_at": completed.isoformat() if completed else None,
        "end_to_end_seconds": (completed - created).total_seconds() if created and completed else None,
        "audio_seconds": (duration_ms or 0) / 1000,
        "stt_seconds": meta.get("elapsed_seconds"),
        "requested_language": meta.get("requested_language"),
        "transcript": transcript,
        "answer": answer,
        "uncertain": uncertain,
        "evidence_frames": evidence,
        "error_code": error,
    })

out = root / ".local" / "diag" / "test-data-export.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({
    "questions": records,
    "frames_total": frames[0],
    "sessions_with_frames": frames[1],
    "sessions_total": sessions,
}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"Exported {len(records)} questions to {out}")
