import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audit_chain
import batch_queue
import config_policy
import document_policy
import main
import secure_backup


class OperationsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = main.load_config()
        self.config_path = self.root / "config.json"
        self.config_path.write_text(json.dumps(self.config, ensure_ascii=False), encoding="utf-8")
        for key, value in (("DB_PATH", self.root / "live.db"), ("CONFIG_PATH", self.config_path)):
            p = patch.object(main, key, value); p.start(); self.addCleanup(p.stop)
        main.init_db()
        self.source = self.root / "input"; self.source.mkdir()
        for n in range(3): (self.source / f"{n}.txt").write_text(f"업무 문서 {n}", encoding="utf-8")
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__(); self.addCleanup(self.output.__exit__, None, None, None)

    def test_pause_resume_and_audit(self):
        job = batch_queue.enqueue(main, self.source, self.config)
        def scan(folder, config, paths):
            batch_queue.pause(main, job)
            return set(paths)
        with patch.object(main, "scan", side_effect=scan):
            self.assertTrue(batch_queue.run(main, job))
        self.assertEqual(batch_queue.jobs(main)[0]["state"], "PAUSED")
        batch_queue.prepare_resume(main, job)
        with patch.object(main, "scan", side_effect=lambda f, c, p: set(p)):
            self.assertTrue(batch_queue.run(main, job))
        self.assertEqual(batch_queue.jobs(main)[0]["finished"], 3)
        with main.connect() as db:
            self.assertTrue(audit_chain.verify(db)[0])
            db.execute("UPDATE audit_events SET actor='changed' WHERE id=(SELECT MIN(id) FROM audit_events)")
            self.assertFalse(audit_chain.verify(db)[0])

    def test_changed_source_retry_and_config_guard(self):
        job = batch_queue.enqueue(main, self.source, self.config)
        (self.source / "0.txt").write_text("changed", encoding="utf-8")
        with patch.object(main, "scan", side_effect=lambda f, c, p: set(p)):
            self.assertFalse(batch_queue.run(main, job))
            self.assertEqual(batch_queue.jobs(main)[0]["failed"], 1)
            batch_queue.prepare_resume(main, job, retry=True, refresh=True)
            self.assertTrue(batch_queue.run(main, job))
        other = batch_queue.enqueue(main, self.source, self.config)
        changed = dict(self.config, review_threshold=.99)
        with patch.object(main, "load_config", return_value=changed):
            self.assertFalse(batch_queue.run(main, other))
        self.assertEqual(batch_queue.jobs(main)[0]["state"], "PAUSED")

    def test_interrupted_worker_recovery(self):
        job = batch_queue.enqueue(main, self.source, self.config)
        with main.connect() as db:
            db.execute("UPDATE batch_jobs SET state='RUNNING',owner_pid=99999999 WHERE id=?", (job,))
            db.execute("UPDATE batch_items SET state='RUNNING' WHERE job_id=? AND path LIKE '%0.txt'", (job,))
        with patch.object(batch_queue.copy_jobs, "alive", return_value=False):
            batch_queue.prepare_resume(main, job)
        with patch.object(main, "scan", side_effect=lambda f, c, p: set(p)):
            self.assertTrue(batch_queue.run(main, job))

    def test_duplicate_and_single_worker(self):
        (self.source / "duplicate.txt").write_bytes((self.source / "0.txt").read_bytes())
        first = batch_queue.enqueue(main, self.source, self.config)
        second = batch_queue.enqueue(main, self.source, self.config)
        with main.connect() as db:
            db.execute("UPDATE batch_jobs SET state='RUNNING',owner_pid=? WHERE id=?", (os.getpid(), first))
        with self.assertRaises(ValueError): batch_queue.run(main, second)
        with main.connect() as db:
            db.execute("UPDATE batch_jobs SET state='PAUSED',owner_pid=NULL WHERE id=?", (first,))
        with patch.object(main, "scan", side_effect=lambda f, c, p: set(p)) as scan:
            self.assertTrue(batch_queue.run(main, second))
            self.assertEqual(scan.call_count, 3)
        with main.connect() as db:
            self.assertTrue(db.execute("SELECT 1 FROM audit_events WHERE event='BATCH_DUPLICATE_SKIPPED'").fetchone())

    def test_invalid_config_pauses_after_current_file(self):
        job = batch_queue.enqueue(main, self.source, self.config)
        def scan(folder, config, paths):
            self.config_path.write_text("{", encoding="utf-8")
            return set(paths)
        with patch.object(main, "scan", side_effect=scan):
            self.assertFalse(batch_queue.run(main, job))
        self.assertEqual(batch_queue.jobs(main)[0]["state"], "PAUSED")

    def test_source_changed_during_scan_is_failed(self):
        job = batch_queue.enqueue(main, self.source, self.config)
        def scan(folder, config, paths):
            paths[0].write_text("changed during analysis", encoding="utf-8")
            return set(paths)
        with patch.object(main, "scan", side_effect=scan):
            self.assertFalse(batch_queue.run(main, job))
        self.assertEqual(batch_queue.jobs(main)[0]["failed"], 3)

    def test_category_validation(self):
        for name in ("../x", "CON", "bad:", "a/b", " "):
            with self.assertRaises(ValueError): config_policy.validate_categories([name], {name: "기준"}, [])
        with self.assertRaises(ValueError):
            config_policy.validate_categories(["A", "a"], {"A": "기준", "a": "기준"}, [])

    def test_heading_context_hints(self):
        self.assertEqual(document_policy.primary_hint("가전 관리\n집에서 쓰는 청소기의 필터를 씻었습니다."), "기타 문서")
        self.assertEqual(document_policy.primary_hint("분기 예산 계획\n사업 목표에 따른 비용과 프로젝트 일정입니다."), "업무자료")
        self.assertIsNone(document_policy.primary_hint("개인 공부\n집에서 학습 목표와 연습 문제를 정했습니다."))
        self.assertIsNone(document_policy.primary_hint("가족 여행\n회사 프로젝트의 고객 일정과 비용을 확인합니다."))
        self.assertEqual(document_policy.primary_hint("베란다 화분 기록 | 개인 취미 기록\n대상: 예시사업부 2팀\n집에서 화분을 돌봅니다."), "기타 문서")
        self.assertEqual(document_policy.primary_hint("교육장 주차비 정산\n카드 승인 603921, 결제 완료."), "영수증")
        self.assertEqual(document_policy.primary_hint("우편 발송 납부 확인\n현금 수납 완료, 거래번호 504731."), "영수증")
        self.assertIsNone(document_policy.primary_hint("주차비 정산 계획\n결제 예정 금액을 검토합니다."))

    def test_sparse_ocr_retries_page_segmentation(self):
        import pymupdf
        pdf = self.root / "blank.pdf"
        with pymupdf.open() as doc:
            doc.new_page(); doc.save(pdf)
        with patch("pytesseract.image_to_string", side_effect=["", "영수증 승인 금액 35000원"]) as ocr:
            result = main.ocr_pdf(pdf, self.config, [0], indexed=True)
        self.assertIn("35000", result[0][1])
        self.assertEqual(ocr.call_args.kwargs["config"], "--psm 6")

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_encrypted_backup_restore_and_tamper(self):
        backup = self.root / "backup.lfsbak"
        secure_backup.create(main, backup)
        target = self.root / "restored"
        secure_backup.restore(main, backup, target)
        self.assertTrue((target / "data" / "aisorter.db").is_file())
        with self.assertRaises(FileExistsError): secure_backup.restore(main, backup, target)
        with self.assertRaises(FileExistsError): secure_backup.create(main, backup)
        damaged = self.root / "damaged.lfsbak"
        contents = bytearray(backup.read_bytes()); contents[-5] ^= 1; damaged.write_bytes(contents)
        with self.assertRaises((ValueError, OSError)):
            secure_backup.restore(main, damaged, self.root / "invalid")
        self.assertFalse((self.root / "invalid").exists())
