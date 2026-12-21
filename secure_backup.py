"""Windows user-bound encrypted backups with verified, non-overwriting restore."""
import ctypes
import hashlib
import json
import os
import shutil
import sqlite3
import struct
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

import audit_chain
import copy_jobs
import config_policy

MAGIC = b"LFSBACKUP1\n"
CHUNK = 1024 * 1024


def protect(data, decrypt=False):
    if os.name != "nt": raise OSError("암호화 백업은 Windows DPAPI가 필요합니다.")
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data), buffer)
    result = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise OSError("DPAPI 복호화 실패" if decrypt else "DPAPI 암호화 실패")
    try: return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(CHUNK), b""): h.update(block)
    return h.hexdigest()


def encrypt(source, output):
    digest, index = hashlib.sha256(), 0
    with Path(source).open("rb") as src, Path(output).open("xb") as dst:
        dst.write(MAGIC)
        for block in iter(lambda: src.read(CHUNK), b""):
            digest.update(block)
            sealed = protect(b"D" + struct.pack(">Q", index) + block)
            dst.write(struct.pack(">I", len(sealed))); dst.write(sealed); index += 1
        sealed = protect(b"E" + struct.pack(">Q", index) + digest.digest())
        dst.write(struct.pack(">I", len(sealed))); dst.write(sealed)
        dst.flush(); os.fsync(dst.fileno())


def decrypt(source, output):
    digest, index = hashlib.sha256(), 0
    with Path(source).open("rb") as src, Path(output).open("xb") as dst:
        if src.read(len(MAGIC)) != MAGIC: raise ValueError("백업 형식이 올바르지 않습니다.")
        while True:
            size = src.read(4)
            if len(size) != 4: raise ValueError("백업이 중간에 잘렸습니다.")
            length = struct.unpack(">I", size)[0]
            if not 0 < length <= CHUNK + 65536: raise ValueError("백업 블록 크기가 잘못되었습니다.")
            sealed = src.read(length)
            if len(sealed) != length: raise ValueError("백업이 중간에 잘렸습니다.")
            data = protect(sealed, decrypt=True)
            if len(data) < 9 or struct.unpack(">Q", data[1:9])[0] != index:
                raise ValueError("백업 블록 순서가 잘못되었습니다.")
            if data[:1] == b"E":
                if data[9:] != digest.digest() or src.read(1): raise ValueError("백업 무결성 오류")
                return
            if data[:1] != b"D": raise ValueError("백업 블록 형식 오류")
            digest.update(data[9:]); dst.write(data[9:]); index += 1


def validate_database(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("DB 무결성 검사가 실패했습니다.")
        ok, count, bad = audit_chain.verify(db)
        if not ok: raise ValueError(f"감사 기록 무결성 오류: {bad}")
        return count


def create(store, output):
    output = Path(output).resolve()
    if output.exists(): raise FileExistsError("기존 백업을 덮어쓰지 않습니다.")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name("." + output.name + "." + os.urandom(12).hex() + ".part")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = root / "aisorter.db"
            with store.connect() as src, closing(sqlite3.connect(snapshot)) as dst:
                src.backup(dst)
            validate_database(snapshot)
            config = root / "config.json"
            config.write_text(store.CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")
            store.load_config()
            manifest = {"version": 1, "sha256": {p.name: sha(p) for p in (snapshot, config)}}
            archive = root / "bundle.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                for p in (snapshot, config): z.write(p, p.name)
                z.writestr("manifest.json", json.dumps(manifest))
            encrypt(archive, temporary)
        copy_jobs.publish(temporary, output)
    finally:
        if temporary.exists(): temporary.unlink()
    return output


def restore(store, backup, target):
    target = Path(target).resolve()
    if target.exists(): raise FileExistsError("복구 대상은 존재하지 않는 새 폴더여야 합니다.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = root / "bundle.zip"
        decrypt(backup, archive)
        with zipfile.ZipFile(archive) as z:
            names = z.namelist()
            if sorted(names) != sorted(["aisorter.db", "config.json", "manifest.json"]):
                raise ValueError("백업 파일 목록이 잘못되었습니다.")
            if any(i.file_size > 4 * 1024**3 for i in z.infolist()):
                raise ValueError("백업 항목이 너무 큽니다.")
            manifest = json.loads(z.read("manifest.json"))
            if manifest.get("version") != 1: raise ValueError("지원하지 않는 백업 버전입니다.")
            for name in ("aisorter.db", "config.json"):
                with z.open(name) as src, (root / name).open("xb") as dst: shutil.copyfileobj(src, dst, CHUNK)
                if sha(root / name) != manifest["sha256"][name]: raise ValueError("백업 해시 불일치")
        config = json.loads((root / "config.json").read_text(encoding="utf-8"))
        config_policy.validate_categories(config["categories"], config_policy.effective_rules(config),
                                          config.get("review_categories", ["계약서", "취업"]))
        validate_database(root / "aisorter.db")
        target.mkdir(parents=True, exist_ok=False)
        created = []
        try:
            (target / "data").mkdir()
            for src, dst in ((root / "config.json", target / "config.json"),
                             (root / "aisorter.db", target / "data" / "aisorter.db")):
                with src.open("rb") as a, dst.open("xb") as b:
                    created.append(dst)
                    shutil.copyfileobj(a, b, CHUNK)
        except BaseException:
            for path in created:
                path.unlink(missing_ok=True)
            try: (target / "data").rmdir(); target.rmdir()
            except OSError: pass
            raise
    return target
