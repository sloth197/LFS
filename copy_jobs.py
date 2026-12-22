"""Journaled copies. Recovery never removes a final destination."""
import ctypes
import os
import shutil
import sqlite3
import uuid
from pathlib import Path

ACTIVE = ("PREPARED", "READY", "PUBLISHED", "NEEDS_REVIEW")


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS copy_jobs (
        job_id TEXT PRIMARY KEY, record_id INTEGER NOT NULL, source TEXT NOT NULL,
        destination TEXT NOT NULL, temporary TEXT NOT NULL, file_hash TEXT NOT NULL,
        stage TEXT NOT NULL, owner_pid INTEGER, message TEXT)""")


def stage(store, job, value, message=""):
    with store.connect() as db:
        db.execute("UPDATE copy_jobs SET stage=?,message=? WHERE job_id=?", (value, message, job))


def publish(temporary, destination):
    # Windows rename refuses an existing destination. POSIX link is exclusive.
    if os.name == "nt":
        os.rename(temporary, destination)
    else:
        os.link(temporary, destination)
        temporary.unlink()


def owned_temp(row):
    path = Path(row["temporary"])
    destination = Path(row["destination"])
    return (path.parent == destination.parent and path.name == f".lfs-{row['job_id']}.part"
            and not path.is_symlink())


def finish(store, row):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT status FROM classifications WHERE id=?", (row["record_id"],)).fetchone()
        if not current or current["status"] not in {"CLASSIFIED", "REVIEW_REQUIRED"}:
            raise ValueError("분류 기록 상태가 변경되었습니다.")
        db.execute("UPDATE classifications SET status='CONFIRMED',destination_path=?,action='COPIED' WHERE id=?",
                   (row["destination"], row["record_id"]))
        db.execute("UPDATE copy_jobs SET stage='DONE',message='' WHERE job_id=?", (row["job_id"],))
        store.audit(db, row["record_id"], "COPIED", destination=row["destination"], file_hash=row["file_hash"])


def approve(store, ids, root, categories):
    success = True
    for record_id in ids:
        job = uuid.uuid4().hex
        try:
            with store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT * FROM classifications WHERE id=?", (record_id,)).fetchone()
                if not row or row["status"] not in {"CLASSIFIED", "REVIEW_REQUIRED"}:
                    raise ValueError("승인할 수 없는 기록입니다.")
                category = row["category"]
                if category not in categories or Path(category).name != category or category in {".", ".."}:
                    raise ValueError("잘못된 카테고리입니다.")
                if db.execute("SELECT 1 FROM copy_jobs WHERE record_id=? AND stage IN (?,?,?,?)",
                              (record_id, *ACTIVE)).fetchone():
                    raise ValueError("미완료 복사 작업을 먼저 복구하세요.")
                source = Path(row["source_path"])
                if store.file_hash(source) != row["file_hash"]:
                    raise ValueError("분석 후 원본이 변경되었습니다.")
                output_root = Path(root).resolve()
                folder = output_root / category
                if folder.resolve() != folder:
                    raise ValueError("카테고리 폴더의 링크 또는 연결 지점은 허용하지 않습니다.")
                folder.mkdir(parents=True, exist_ok=True)
                if folder.resolve() != folder:
                    raise ValueError("카테고리 폴더 경로가 변경되었습니다.")
                destination = store.unique_path(folder / source.name)
                reserved = {r[0] for r in db.execute("SELECT destination FROM copy_jobs WHERE stage IN (?,?,?,?)", ACTIVE)}
                for n in range(1, 10000):
                    if str(destination) not in reserved and not destination.exists(): break
                    destination = folder / f"{source.stem} ({n}){source.suffix}"
                else: raise OSError("저장 이름 한도를 초과했습니다.")
                temporary = folder / f".lfs-{job}.part"
                db.execute("INSERT INTO copy_jobs VALUES (?,?,?,?,?,?,?,?,?)",
                           (job, record_id, str(source), str(destination), str(temporary),
                            row["file_hash"], "PREPARED", os.getpid(), ""))
                digest = row["file_hash"]
            with source.open("rb") as src, temporary.open("xb") as out:
                shutil.copyfileobj(src, out, 1024 * 1024)
                out.flush(); os.fsync(out.fileno())
            if store.file_hash(temporary) != digest: raise ValueError("복사 해시가 일치하지 않습니다.")
            shutil.copystat(source, temporary)
            stage(store, job, "READY")
            publish(temporary, destination)
            stage(store, job, "PUBLISHED")
            with store.connect() as db:
                job_row = db.execute("SELECT * FROM copy_jobs WHERE job_id=?", (job,)).fetchone()
            finish(store, job_row)
            print(f"복사 완료({record_id}): {destination}")
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            success = False
            try:
                stage(store, job, "NEEDS_REVIEW", type(exc).__name__)
            except (OSError, sqlite3.Error):
                print(f"작업 기록 갱신 실패({job}): 데이터베이스 복구 후 복사 작업을 확인하세요.")
            print(f"승인 실패({record_id}): {exc}")
    return success


def alive(pid):
    if not pid: return False
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x1000, False, int(pid))
        if not handle: return ctypes.get_last_error() != 87
        code = ctypes.c_ulong()
        try:
            return bool(kernel.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))) and code.value == 259
        finally: kernel.CloseHandle(ctypes.c_void_p(handle))
    try: os.kill(int(pid), 0); return True
    except ProcessLookupError: return False
    except PermissionError: return True


def pending(store):
    with store.connect() as db:
        return db.execute("SELECT * FROM copy_jobs WHERE stage IN (?,?,?,?)", ACTIVE).fetchall()


def recover(store, job, action):
    with store.connect() as db:
        row = db.execute("SELECT * FROM copy_jobs WHERE job_id=?", (job,)).fetchone()
    if not row or row["stage"] not in ACTIVE: raise ValueError("복구할 작업이 없습니다.")
    if row["stage"] != "NEEDS_REVIEW" and alive(row["owner_pid"]):
        raise ValueError("복사 프로세스가 실행 중입니다. 종료 후 복구하세요.")
    temporary, destination = Path(row["temporary"]), Path(row["destination"])
    if not owned_temp(row): raise ValueError("임시 파일 경로를 확인할 수 없습니다.")
    if action == "abandon":
        if temporary.exists(): temporary.unlink()
        stage(store, job, "ABORTED", "사용자 중단. 최종 파일은 유지됨")
    elif action == "resume":
        if destination.exists() or not temporary.is_file() or store.file_hash(temporary) != row["file_hash"]:
            raise ValueError("안전하게 재개할 수 없습니다. 최종 파일과 임시 파일을 확인하세요.")
        publish(temporary, destination)
        stage(store, job, "PUBLISHED")
        finish(store, row)
    elif action == "confirm":
        if not destination.is_file() or store.file_hash(destination) != row["file_hash"]:
            raise ValueError("최종 파일 해시가 일치하지 않습니다.")
        finish(store, row)
        if temporary.exists(): temporary.unlink()
    else: raise ValueError("지원하지 않는 복구 작업입니다.")
