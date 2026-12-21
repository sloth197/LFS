"""Persistent, cooperative single-worker file queue."""
import json
import time
import uuid
import os
from datetime import datetime, timezone
from pathlib import Path
import copy_jobs
import config_policy


def now():
    return datetime.now(timezone.utc).isoformat()


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS batch_jobs (
        id TEXT PRIMARY KEY, root TEXT NOT NULL, config_json TEXT NOT NULL, fingerprint TEXT NOT NULL,
        state TEXT NOT NULL, owner_pid INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS batch_items (
        job_id TEXT NOT NULL, path TEXT NOT NULL, file_hash TEXT NOT NULL, state TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, seconds REAL, error TEXT,
        PRIMARY KEY(job_id,path))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_batch_items_state ON batch_items(job_id,state)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_batch_items_hash ON batch_items(job_id,file_hash,state)")


def enqueue(store, root, config):
    root = Path(root).resolve()
    if not root.is_dir(): raise ValueError("입력 폴더가 없습니다.")
    extensions = set(config["input_extensions"])
    paths = sorted({p.resolve() for p in root.rglob("*") if p.is_file() and p.suffix.lower() in extensions
                    and p.resolve().is_relative_to(root)})
    if not paths: raise ValueError("지원 문서가 없습니다.")
    items = []
    for path in paths:
        try: items.append((str(path), store.file_hash(path), "PENDING", None))
        except OSError: items.append((str(path), "", "FAILED", "READ_ERROR"))
    job = uuid.uuid4().hex
    fp = config_policy.fingerprint(config, store.POLICY_VERSION)
    with store.connect() as db:
        db.execute("INSERT INTO batch_jobs VALUES (?,?,?,?,?,?,?,?)",
                   (job, str(root), json.dumps(config, ensure_ascii=False), fp, "QUEUED", None, now(), now()))
        db.executemany("INSERT INTO batch_items(job_id,path,file_hash,state,error) VALUES (?,?,?,?,?)",
                       [(job, *item) for item in items])
        store.audit(db, None, "BATCH_CREATED", job_id=job, count=len(items), fingerprint=fp)
    return job


def jobs(store):
    with store.connect() as db:
        return db.execute("""SELECT j.*, (SELECT COUNT(*) FROM batch_items i WHERE i.job_id=j.id) total,
            (SELECT COUNT(*) FROM batch_items i WHERE i.job_id=j.id AND i.state IN ('DONE','FAILED')) finished,
            (SELECT COUNT(*) FROM batch_items i WHERE i.job_id=j.id AND i.state='FAILED') failed
            FROM batch_jobs j ORDER BY created_at DESC""").fetchall()


def set_state(store, job, state):
    with store.connect() as db:
        db.execute("UPDATE batch_jobs SET state=?,owner_pid=NULL,updated_at=? WHERE id=?", (state, now(), job))


def pause(store, job):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT state FROM batch_jobs WHERE id=?", (job,)).fetchone()
        if not row or row["state"] not in {"QUEUED", "RUNNING", "PAUSING"}:
            raise ValueError("일시정지할 작업이 없습니다.")
        db.execute("UPDATE batch_jobs SET state=?,updated_at=? WHERE id=?",
                   ("PAUSED" if row["state"] == "QUEUED" else "PAUSING", now(), job))
        store.audit(db, None, "BATCH_PAUSE_REQUESTED", job_id=job)


def prepare_resume(store, job, retry=False, refresh=False):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM batch_jobs WHERE id=?", (job,)).fetchone()
        if not row: raise ValueError("작업이 없습니다.")
        if row["owner_pid"] and copy_jobs.alive(row["owner_pid"]):
            raise ValueError("작업 프로세스가 실행 중입니다.")
        if retry and row["state"] != "COMPLETED_WITH_ERRORS":
            raise ValueError("실패가 있는 완료 작업만 재시도할 수 있습니다.")
        if not retry and row["state"] not in {"PAUSED", "RUNNING", "PAUSING", "QUEUED"}:
            raise ValueError("재개할 수 없는 작업입니다.")
        if retry:
            failed = db.execute("SELECT path FROM batch_items WHERE job_id=? AND state='FAILED'", (job,)).fetchall()
            for item in failed:
                digest = store.file_hash(Path(item["path"])) if refresh else None
                if refresh:
                    db.execute("UPDATE batch_items SET file_hash=? WHERE job_id=? AND path=?", (digest, job, item["path"]))
            db.execute("UPDATE batch_items SET state='PENDING',error=NULL WHERE job_id=? AND state='FAILED'", (job,))
        db.execute("UPDATE batch_items SET state='PENDING' WHERE job_id=? AND state='RUNNING'", (job,))
        db.execute("UPDATE batch_jobs SET state='QUEUED',owner_pid=NULL,updated_at=? WHERE id=?", (now(), job))
        store.audit(db, None, "BATCH_RETRY" if retry else "BATCH_RESUME", job_id=job)


def run(store, job):
    current = store.load_config()
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM batch_jobs WHERE id=?", (job,)).fetchone()
        if not row or row["state"] != "QUEUED": raise ValueError("대기 중인 작업만 시작할 수 있습니다.")
        others = db.execute("SELECT owner_pid FROM batch_jobs WHERE id<>? AND state IN ('RUNNING','PAUSING')", (job,))
        if any(copy_jobs.alive(other["owner_pid"]) for other in others):
            raise ValueError("다른 대기열 작업이 실행 중입니다. 완료 또는 일시정지 후 재개하세요.")
        config = json.loads(row["config_json"])
        if config_policy.fingerprint(current, store.POLICY_VERSION) != row["fingerprint"]:
            db.execute("UPDATE batch_jobs SET state='PAUSED',updated_at=? WHERE id=?", (now(), job))
            print("설정이 변경되었습니다. 기존 작업은 보존하고 새 작업을 만드세요.", flush=True)
            return False
        db.execute("UPDATE batch_jobs SET state='RUNNING',owner_pid=?,updated_at=? WHERE id=?", (os.getpid(), now(), job))
        store.audit(db, None, "BATCH_STARTED", job_id=job)
        counts = db.execute("SELECT COUNT(*),SUM(state IN ('DONE','FAILED')) FROM batch_items WHERE job_id=?", (job,)).fetchone()
        print(f"QUEUE_PROGRESS {counts[1] or 0} {counts[0]}", flush=True)
    while True:
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            state = db.execute("SELECT state FROM batch_jobs WHERE id=?", (job,)).fetchone()[0]
            if state == "PAUSING":
                db.execute("UPDATE batch_jobs SET state='PAUSED',owner_pid=NULL,updated_at=? WHERE id=?", (now(), job))
                store.audit(db, None, "BATCH_PAUSED", job_id=job)
                return True
            try:
                current_fingerprint = config_policy.fingerprint(store.load_config(), store.POLICY_VERSION)
            except (OSError, ValueError, TypeError, KeyError):
                current_fingerprint = None
            if current_fingerprint != row["fingerprint"]:
                db.execute("UPDATE batch_jobs SET state='PAUSED',owner_pid=NULL,updated_at=? WHERE id=?", (now(), job))
                store.audit(db, None, "BATCH_CONFIG_CHANGED", job_id=job)
                print("설정이 변경되어 작업을 일시정지했습니다.", flush=True)
                return False
            item = db.execute("SELECT * FROM batch_items WHERE job_id=? AND state='PENDING' ORDER BY path LIMIT 1", (job,)).fetchone()
            if not item:
                failed = db.execute("SELECT COUNT(*) FROM batch_items WHERE job_id=? AND state='FAILED'", (job,)).fetchone()[0]
                db.execute("UPDATE batch_jobs SET state=?,owner_pid=NULL,updated_at=? WHERE id=?",
                           ("COMPLETED_WITH_ERRORS" if failed else "COMPLETED", now(), job))
                store.audit(db, None, "BATCH_FINISHED", job_id=job, failed=failed)
                return not failed
            db.execute("UPDATE batch_items SET state='RUNNING',attempts=attempts+1 WHERE job_id=? AND path=?", (job, item["path"]))
            duplicate = config.get("skip_duplicates", True) and db.execute(
                "SELECT 1 FROM batch_items WHERE job_id=? AND file_hash=? AND state='DONE' LIMIT 1",
                (job, item["file_hash"])).fetchone()
        start = time.perf_counter()
        error = None
        try:
            path = Path(item["path"])
            if store.file_hash(path) != item["file_hash"]: raise ValueError("SOURCE_CHANGED")
            if not duplicate and path not in store.scan(path.parent, config, [path]): error = "CLASSIFICATION_FAILED"
            if store.file_hash(path) != item["file_hash"]: raise ValueError("SOURCE_CHANGED")
        except (OSError, ValueError, RuntimeError) as exc:
            error = "SOURCE_CHANGED" if str(exc) == "SOURCE_CHANGED" else type(exc).__name__
        seconds = time.perf_counter() - start
        with store.connect() as db:
            db.execute("UPDATE batch_items SET state=?,seconds=?,error=? WHERE job_id=? AND path=?",
                       ("FAILED" if error else "DONE", seconds, error, job, item["path"]))
            if duplicate and not error:
                store.audit(db, None, "BATCH_DUPLICATE_SKIPPED", job_id=job, file_hash=item["file_hash"])
            counts = db.execute("SELECT COUNT(*),SUM(state IN ('DONE','FAILED')) FROM batch_items WHERE job_id=?", (job,)).fetchone()
        print(f"QUEUE_PROGRESS {counts[1]} {counts[0]}", flush=True)
