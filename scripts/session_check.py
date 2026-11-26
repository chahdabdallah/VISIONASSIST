"""Read-only: list the latest phone sessions (no secrets printed)."""
import os, re
from pathlib import Path
import psycopg
root = Path(__file__).resolve().parents[1]
line = next(l for l in (root / '.env').read_text(encoding='utf-8-sig').splitlines() if l.startswith('TEST_DATABASE_URL='))
url = line.split('=', 1)[1].strip().strip('"').strip("'").replace('postgresql+psycopg://', 'postgresql://')
with psycopg.connect(url, connect_timeout=5) as conn:
    rows = conn.execute("select created_at, status, stop_requested_at, updated_at from sessions order by created_at desc limit 8").fetchall()
    for r in rows:
        print(*[str(x)[:19] if x else '-' for x in r], sep=' | ')
    cols = [c[0] for c in conn.execute("select column_name from information_schema.columns where table_name='frames'").fetchall()]
    if 'created_at' in cols:
        n = conn.execute("select count(*), max(created_at) from frames where created_at > now() - interval '1 hour'").fetchone()
        print('frames last hour:', n)
