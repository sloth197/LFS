import errno
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import copy_jobs
import main


class FaultInjectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        p = patch.object(main, "DB_PATH", self.root / "test.sqlite")
        p.start(); self.addCleanup(p.stop)
        main.init_db()
        self.source = self.root / "원본.txt"
        self.source.write_text("원본 보존 확인", encoding="utf-8")
        self.digest = main.file_hash(self.source)
        main.save_result(self.source, self.digest, ("업무자료", .95, "확인"), main.load_config())
        self.output = self.root / "output"

    def approve(self):
        return main.approve([1], self.output)

    def assert_original_preserved(self):
        self.assertEqual(main.file_hash(self.source), self.digest)

    def test_disk_full_during_copy(self):
        with patch.object(copy_jobs.shutil, "copyfileobj", side_effect=OSError(errno.ENOSPC, "disk full")):
            self.assertFalse(self.approve())
        self.assert_original_preserved()
        job = copy_jobs.pending(main)[0]
        self.assertFalse(Path(job["destination"]).exists())
        copy_jobs.recover(main, job["job_id"], "abandon")
        self.assertFalse(Path(job["temporary"]).exists())

    def test_permission_or_network_failure_on_publish(self):
        for error in (PermissionError("denied"), OSError(errno.ENETUNREACH, "network unavailable")):
            with self.subTest(error=type(error).__name__):
                with patch.object(copy_jobs, "publish", side_effect=error):
                    self.assertFalse(self.approve())
                job = copy_jobs.pending(main)[0]
                self.assertFalse(Path(job["destination"]).exists())
                copy_jobs.recover(main, job["job_id"], "abandon")
                self.assert_original_preserved()

    def test_publish_then_journal_failure_can_confirm(self):
        original = copy_jobs.stage
        def fail_once(store, job, value, message=""):
            if value == "PUBLISHED": raise OSError("journal unavailable")
            return original(store, job, value, message)
        with patch.object(copy_jobs, "stage", side_effect=fail_once):
            self.assertFalse(self.approve())
        job = copy_jobs.pending(main)[0]
        self.assertTrue(Path(job["destination"]).exists())
        copy_jobs.recover(main, job["job_id"], "confirm")
        self.assertFalse(copy_jobs.pending(main))
        self.assert_original_preserved()

    def test_corrupt_temporary_cannot_resume(self):
        with patch.object(copy_jobs, "publish", side_effect=OSError("offline")):
            self.assertFalse(self.approve())
        job = copy_jobs.pending(main)[0]
        Path(job["temporary"]).write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            copy_jobs.recover(main, job["job_id"], "resume")
        self.assertFalse(Path(job["destination"]).exists())
        copy_jobs.recover(main, job["job_id"], "abandon")
        self.assert_original_preserved()

    def test_database_unavailable_after_publish_preserves_copy(self):
        original = copy_jobs.stage
        def offline(store, job, value, message=""):
            if value in {"PUBLISHED", "NEEDS_REVIEW"}:
                raise sqlite3.OperationalError("database unavailable")
            return original(store, job, value, message)
        with patch.object(copy_jobs, "stage", side_effect=offline):
            self.assertFalse(self.approve())
        job = copy_jobs.pending(main)[0]
        self.assertTrue(Path(job["destination"]).is_file())
        with patch.object(copy_jobs, "alive", return_value=False):
            copy_jobs.recover(main, job["job_id"], "confirm")
        self.assert_original_preserved()

    @unittest.skipUnless(os.name == "nt", "Windows 파일 잠금 시험")
    def test_windows_exclusive_file_lock(self):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        handle = kernel.CreateFileW(str(self.source), 0x80000000, 0, None, 3, 0x80, None)
        self.assertNotEqual(handle, wintypes.HANDLE(-1).value)
        try:
            self.assertFalse(self.approve())
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))
        self.assert_original_preserved()


if __name__ == "__main__":
    unittest.main()
