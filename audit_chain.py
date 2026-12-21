"""Tamper-evident local audit chain. It is not a substitute for a remote audit service."""
import hashlib
import json


def digest(row, previous):
    data = [row["id"], row["record_id"], row["event"], row["actor"], row["detail"],
            row["created_at"], previous]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def init(db):
    columns = {r[1] for r in db.execute("PRAGMA table_info(audit_events)")}
    if "event_hash" in columns: return
    db.execute("ALTER TABLE audit_events ADD COLUMN previous_hash TEXT")
    db.execute("ALTER TABLE audit_events ADD COLUMN event_hash TEXT")
    previous = ""
    for row in db.execute("SELECT * FROM audit_events ORDER BY id").fetchall():
        current = digest(row, previous)
        db.execute("UPDATE audit_events SET previous_hash=?,event_hash=? WHERE id=?", (previous, current, row["id"]))
        previous = current


def append(db, record_id, event, actor, detail, timestamp):
    if not db.in_transaction: db.execute("BEGIN IMMEDIATE")
    last = db.execute("SELECT event_hash FROM audit_events ORDER BY id DESC LIMIT 1").fetchone()
    previous = last[0] if last else ""
    cursor = db.execute("""INSERT INTO audit_events(record_id,event,actor,detail,created_at,previous_hash)
        VALUES (?,?,?,?,?,?)""", (record_id, event, actor, detail, timestamp, previous))
    row = db.execute("SELECT * FROM audit_events WHERE id=?", (cursor.lastrowid,)).fetchone()
    db.execute("UPDATE audit_events SET event_hash=? WHERE id=?", (digest(row, previous), row["id"]))


def verify(db):
    previous, count = "", 0
    for row in db.execute("SELECT * FROM audit_events ORDER BY id"):
        if row["previous_hash"] != previous or row["event_hash"] != digest(row, previous):
            return False, count, row["id"]
        previous, count = row["event_hash"], count + 1
    return True, count, None
