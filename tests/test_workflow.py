import contextlib
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = main.load_config()
        self.config.update(fallback_model="", cache_text=False)
        for name, value in (("DB_PATH", self.root / "db.sqlite"),
                            ("CACHE_DIR", self.root / "cache")):
            p = patch.object(main, name, value)
            p.start()
            self.addCleanup(p.stop)
        main.init_db()
        self.output = io.StringIO()
        self.redirect = contextlib.redirect_stdout(self.output)
        self.redirect.__enter__()
        self.addCleanup(self.redirect.__exit__, None, None, None)
        self.source = self.root / "receipt.txt"
        self.source.write_text("영수증 35000", encoding="utf-8")

    def classify(self, confidence=.95):
        with patch.object(main, "classify_with_fallback",
                          return_value=(("영수증", confidence, "근거"), self.config)):
            return main.scan(self.root, self.config, [self.source])

    def rows(self):
        with main.connect() as db:
            return db.execute("SELECT * FROM classifications ORDER BY id").fetchall()

    def test_first_run_and_idempotent_scan(self):
        main.init_db()
        self.assertEqual(self.classify(), {self.source})
        self.classify()
        self.assertEqual(len(self.rows()), 1)
        self.assertFalse(main.CACHE_DIR.exists())

    def test_low_confidence_review_and_revision(self):
        self.classify(.4)
        self.assertEqual(self.rows()[0]["status"], "REVIEW_REQUIRED")
        main.revise(1, "계약서", self.config)
        self.assertEqual(self.rows()[0]["category"], "계약서")
        with self.assertRaises(ValueError):
            main.revise(1, "../escape", self.config)

    def test_changed_source_cannot_be_approved(self):
        self.classify()
        self.source.write_text("changed", encoding="utf-8")
        main.approve([1], self.root / "out")
        self.assertEqual(self.rows()[0]["status"], "CLASSIFIED")
        self.assertFalse((self.root / "out").exists())

    def test_copy_collision_undo_and_original(self):
        self.classify()
        folder = self.root / "out" / "영수증"
        folder.mkdir(parents=True)
        existing = folder / self.source.name
        existing.write_text("existing", encoding="utf-8")
        main.approve([1], self.root / "out")
        copy = Path(self.rows()[0]["destination_path"])
        self.assertNotEqual(copy, existing)
        self.assertEqual(copy.read_bytes(), self.source.read_bytes())
        main.undo(1)
        self.assertFalse(copy.exists())
        self.assertTrue(self.source.exists())
        self.assertEqual(existing.read_text(encoding="utf-8"), "existing")

    def test_undo_refuses_modified_copy(self):
        self.classify()
        main.approve([1], self.root / "out")
        copy = Path(self.rows()[0]["destination_path"])
        copy.write_text("modified", encoding="utf-8")
        with self.assertRaises(ValueError):
            main.undo(1)
        self.assertTrue(copy.exists())

    def test_fallback_failure_retains_review_result(self):
        self.config["fallback_model"] = "missing"
        with patch.object(main, "call_ollama", side_effect=[
            ("영수증", .3, "근거"), OSError("offline")]):
            result, used = main.classify_with_fallback(self.config, "a", "b")
        self.assertEqual(result[0], "영수증")
        self.assertEqual(used["ollama_model"], self.config["ollama_model"])
        self.assertIn("보조 모델 실패", result[2])

    def test_failed_classification_can_retry(self):
        with patch.object(main, "classify_with_fallback", side_effect=OSError("offline")):
            self.assertFalse(main.scan(self.root, self.config, [self.source]))
        self.assertEqual(self.rows()[0]["status"], "FAILED")
        self.classify()
        self.assertEqual(self.rows()[-1]["status"], "CLASSIFIED")

    def test_cp949_and_docx_table(self):
        self.source.write_bytes("한글 문서".encode("cp949"))
        self.assertEqual(main.extract_text(self.source), "한글 문서")
        from docx import Document
        doc = Document()
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "계약 내용"
        path = self.root / "table.docx"
        doc.save(path)
        self.assertIn("계약 내용", main.extract_text(path))

    def test_mixed_pdf_only_ocr_blank_pages(self):
        import pymupdf
        path = self.root / "mixed.pdf"
        with pymupdf.open() as doc:
            doc.new_page().insert_text((30, 30), "hello")
            doc.new_page()
            doc.save(path)
        with patch.object(main, "ocr_pdf", return_value=[(1, "scan")]) as ocr:
            text = main.extract_text(path, dict(self.config, ocr_enabled=True))
        self.assertIn("hello", text)
        self.assertIn("scan", text)
        self.assertEqual(ocr.call_args.args[2], [1])

    def test_delete_only_selected_records(self):
        self.classify()
        self.source.write_text("second", encoding="utf-8")
        self.classify()
        main.delete_records([1])
        self.assertEqual([row["id"] for row in self.rows()], [2])
        self.assertTrue(self.source.exists())

    def test_confirmed_record_keeps_undo_and_audit(self):
        self.classify()
        main.approve([1], self.root / "out")
        main.delete_records([1])
        self.assertEqual(self.rows()[0]["status"], "CONFIRMED")
        main.undo(1)
        with main.connect() as db:
            events = [row[0] for row in db.execute("SELECT event FROM audit_events ORDER BY id")]
        self.assertEqual(events, ["CLASSIFIED", "COPIED", "UNDONE"])

    def test_watch_detects_changed_file(self):
        sleeps = 0
        def advance(_):
            nonlocal sleeps
            sleeps += 1
            if sleeps == 2:
                self.source.write_text("changed content with a different size", encoding="utf-8")
            if sleeps == 4:
                raise KeyboardInterrupt
        with patch.object(main, "scan", side_effect=lambda _, config, paths: set(paths)) as scan:
            with patch.object(main.time, "sleep", side_effect=advance):
                main.watch(self.root, self.config, 1)
        self.assertEqual(scan.call_count, 2)

    def test_remote_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            main.call_ollama(dict(self.config, ollama_endpoint="https://example.com"), "a", "secret")

    def test_ollama_http_contract(self):
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, payload))
                if self.path == "/api/show":
                    result = {"details": {"family": "qwen"}, "model_info": {"general.name": "local"}}
                else:
                    result = {"response": json.dumps({"category": "영수증", "confidence": .91,
                        "reason": "결제 내역", "evidence": "결제 내역", "uncertain": False})}
                body = json.dumps(result).encode()
                self.send_response(200); self.end_headers(); self.wfile.write(body)
            def log_message(self, *args):
                pass
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            config = dict(self.config, ollama_endpoint=f"http://127.0.0.1:{server.server_port}")
            result = main.call_ollama(config, "receipt.txt", "결제 내역")
            server.shutdown(); thread.join(timeout=5)
        self.assertEqual(result[0], "영수증")
        self.assertEqual(requests[0][0], "/api/show")
        self.assertEqual(requests[1][0], "/api/generate")
        self.assertFalse(requests[1][1]["stream"])


if __name__ == "__main__":
    unittest.main()
