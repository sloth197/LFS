import json
import os
import tempfile
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import copy_jobs
import document_policy as policy
import evaluation
import local_ollama
import main


class BusinessControls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        p = patch.object(main, "DB_PATH", self.root / "test.db")
        p.start(); self.addCleanup(p.stop)
        main.init_db()
        self.config = main.load_config()
        self.source = self.root / "source.txt"
        self.source.write_text("개인 취미 기록. 집에서 화분 물 주기를 확인합니다.", encoding="utf-8")

    def test_chunk_sampling_and_evidence(self):
        parts, sampled = policy.chunks("가" * 1200, 100, 3)
        self.assertTrue(sampled)
        self.assertEqual([p[0] for p in parts], [0, 600, 1100])
        self.assertEqual(policy.evidence_span("결제  금액 35000원", "결제 금액"), (0, 6))
        self.assertIsNone(policy.evidence_span("본문", "없는 인용"))

    def test_conflict_and_missing_evidence_force_review(self):
        result = main.ModelResult("학습", .99, "근거", "없는 인용")
        _, _, _, analysis = policy.combine([(0, self.source.read_text(encoding="utf-8"), result)], False, {}, .9)
        self.assertIn("원문에서 확인되지 않는 근거", analysis["flags"])
        self.assertIn("개인 기록과 예측 분류가 충돌", analysis["flags"])

    def test_heading_conflict_is_reviewed(self):
        text = "카드 매출전표\n가맹점 결제 승인 완료 35000원"
        model = main.ModelResult("업무자료", .99, "근거", "결제 승인")
        category, _, _, analysis = policy.combine([(0, text, model)], False, {}, .9, self.config["categories"])
        self.assertEqual(category, "영수증")
        self.assertIn("제목·본문 기준과 모델 분류 충돌", analysis["flags"])

    def test_attachment_is_never_silently_passed(self):
        text = "출장비 첨부 전표\n철도 승차권 카드 승인 완료"
        model = main.ModelResult("업무자료", .99, "근거", "철도 승차권")
        _, _, _, analysis = policy.combine([(0, text, model)], False, {}, .9)
        self.assertIn("초안·첨부 또는 복합 문서 확인", analysis["flags"])

    def test_cloud_and_remote_addresses_blocked(self):
        with self.assertRaises(ValueError):
            local_ollama.validate_model(dict(self.config, allowed_local_models=["x:cloud"]), "x:cloud")
        with self.assertRaises(ValueError):
            local_ollama.endpoint(dict(self.config, ollama_endpoint="http://example.com"))
        with patch.object(local_ollama, "request", return_value={"remote_host": "remote", "details": {}, "model_info": {}}):
            with self.assertRaises(ValueError):
                local_ollama.validate_model(self.config, self.config["ollama_model"])

    def test_interrupted_copy_can_resume_without_overwrite(self):
        main.save_result(self.source, main.file_hash(self.source), ("기타 문서", .99, "확인"), self.config)
        destination = self.root / "output" / "source.txt"
        destination.parent.mkdir()
        job = "a" * 32
        temporary = destination.parent / f".lfs-{job}.part"
        temporary.write_bytes(self.source.read_bytes())
        with main.connect() as db:
            db.execute("INSERT INTO copy_jobs VALUES (?,?,?,?,?,?,?,?,?)",
                       (job, 1, str(self.source), str(destination), str(temporary),
                        main.file_hash(self.source), "NEEDS_REVIEW", 0, ""))
        copy_jobs.recover(main, job, "resume")
        self.assertEqual(destination.read_bytes(), self.source.read_bytes())
        self.assertFalse(temporary.exists())
        with main.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM classifications").fetchone()[0], "CONFIRMED")

    def test_recovery_refuses_existing_destination(self):
        job = "b" * 32
        destination = self.root / "destination.txt"
        temporary = self.root / f".lfs-{job}.part"
        destination.write_text("기존 파일", encoding="utf-8")
        temporary.write_bytes(self.source.read_bytes())
        with main.connect() as db:
            db.execute("INSERT INTO copy_jobs VALUES (?,?,?,?,?,?,?,?,?)",
                       (job, 1, str(self.source), str(destination), str(temporary),
                        main.file_hash(self.source), "NEEDS_REVIEW", 0, ""))
        with self.assertRaises(ValueError): copy_jobs.recover(main, job, "resume")
        self.assertEqual(destination.read_text(encoding="utf-8"), "기존 파일")
        copy_jobs.recover(main, job, "abandon")
        self.assertTrue(destination.exists())

    def test_evaluation_counts_missing_and_false_pass(self):
        main.save_result(self.source, main.file_hash(self.source), ("학습", .99, "확인"), self.config)
        result = evaluation.report({str(self.source): "기타 문서", str(self.root / "missing.pdf"): "계약서"}, main.DB_PATH)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["false_pass_count"], 1)
        self.assertEqual(result["statuses"]["MISSING"], 1)
        self.assertEqual(result["categories"]["계약서"]["recall"], 0)

    def test_crash_after_publish_can_be_reconciled(self):
        main.save_result(self.source, main.file_hash(self.source), ("기타 문서", .99, "확인"), self.config)
        script = """
import os, sys
from pathlib import Path
import main, copy_jobs
main.DB_PATH = Path(sys.argv[1])
publish = copy_jobs.publish
def crash(src, dst):
    publish(src, dst)
    os._exit(23)
copy_jobs.publish = crash
main.approve([1], Path(sys.argv[2]))
"""
        child = subprocess.run([sys.executable, "-c", script, str(main.DB_PATH), str(self.root / "out")],
                               capture_output=True, timeout=30)
        self.assertEqual(child.returncode, 23, child.stderr)
        jobs = copy_jobs.pending(main)
        self.assertEqual(len(jobs), 1)
        destination = Path(jobs[0]["destination"])
        self.assertTrue(destination.is_file())
        copy_jobs.recover(main, jobs[0]["job_id"], "confirm")
        self.assertFalse(copy_jobs.pending(main))
        self.assertEqual(destination.read_bytes(), self.source.read_bytes())

    def test_copy_failure_leaves_recoverable_job(self):
        main.save_result(self.source, main.file_hash(self.source), ("기타 문서", .99, "확인"), self.config)
        with patch.object(copy_jobs.shutil, "copyfileobj", side_effect=OSError("disk full")):
            self.assertFalse(main.approve([1], self.root / "out"))
        job = copy_jobs.pending(main)[0]
        self.assertEqual(job["stage"], "NEEDS_REVIEW")
        copy_jobs.recover(main, job["job_id"], "abandon")
        self.assertFalse(copy_jobs.pending(main))
        self.assertTrue(self.source.exists())


if __name__ == "__main__":
    unittest.main()
