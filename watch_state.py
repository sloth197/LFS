"""Persist the visible state of a folder-watch session."""
from datetime import datetime, timezone


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS watch_items (
        session TEXT NOT NULL, path TEXT NOT NULL, stamp TEXT NOT NULL,
        state TEXT NOT NULL, record_id INTEGER, updated_at TEXT NOT NULL,
        PRIMARY KEY(session,path))""")


def update(store, session, path, stamp, state, record_id=None):
    if not session: return
    with store.connect() as db:
        db.execute("""INSERT INTO watch_items VALUES (?,?,?,?,?,?)
            ON CONFLICT(session,path) DO UPDATE SET stamp=excluded.stamp,
            state=excluded.state,record_id=excluded.record_id,updated_at=excluded.updated_at""",
            (session, str(path), repr(stamp), state, record_id, datetime.now(timezone.utc).isoformat()))
