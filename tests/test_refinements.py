import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import document_policy as policy
import document_extract
import main
import watch_state


class RefinementTests(unittest.TestCase):
    def test_korean_nda_cannot_pass_as_misc(self):
        text = "정보보호 비밀유지 약정\n정보 수령자는 제공자의 자료를 공개하지 않을 의무가 있다. 양 당사자는 약정에 동의하고 서명한다."
        result = main.ModelResult("기타 문서", .99, "일상", "자료를 공개하지 않을 의무")
        _, _, _, analysis = policy.combine([(0, text, result)], False, {}, .9)
        self.assertIn("계약·약정 문서 가능성 확인", analysis["flags"])
        self.assertIn("분류 목적을 뒷받침하는 근거 부족", analysis["flags"])

    def test_unpaid_receipt_and_same_alternative_require_review(self):
        text = "영수증 양식\n금액 5000원, 결제 예정"
        result = main.ModelResult("영수증", .99, "근거", "결제 예정", alternative="영수증")
        _, _, _, analysis = policy.combine([(0, text, result)], False, {}, .9)
        self.assertIn("실제 결제 완료 여부 확인", analysis["flags"])
        self.assertIn("후보 분류가 동일함", analysis["flags"])

    def test_parking_receipt_conflict_is_reviewed(self):
        text = "출장 주차 정산\n주차장 이용료 7,500원. 신용카드 승인번호 842910, 결제 완료."
        result = main.ModelResult("업무자료", .99, "근거", "결제 완료")
        category, _, _, analysis = policy.combine([(0, text, result)], False, {}, .9)
        self.assertEqual(category, "영수증")
        self.assertIn("제목·본문 기준과 모델 분류 충돌", analysis["flags"])

    def test_same_content_different_paths_have_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            a, b = root / "A.txt", root / "B.txt"
            a.write_text("동일 내용", encoding="utf-8")
            b.write_text("동일 내용", encoding="utf-8")
            with patch.object(main, "DB_PATH", root / "db.sqlite"):
                main.init_db()
                config = main.load_config()
                with patch.object(main, "classify_with_fallback", return_value=(("기타 문서", .95, "확인"), config)):
                    self.assertEqual(main.scan(root, config, [a, b]), {a, b})
                    main.scan(root, config, [a, b])
                with main.connect() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM classifications").fetchone()[0], 2)

    def test_office_formula_and_hidden_sheet_flagged(self):
        import openpyxl
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.xlsx"
            book = openpyxl.Workbook()
            book.active["A1"] = "=1+1"
            book.create_sheet("숨김").sheet_state = "hidden"
            book.save(path)
            text, info = document_extract.office_document(path)
            self.assertIn("숨김", text)
            self.assertIn("Excel 수식 결과 확인", info["issues"])
            self.assertIn("숨김 시트 확인", info["issues"])

    def test_watch_state_is_session_scoped(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(main, "DB_PATH", Path(temp) / "db.sqlite"):
            main.init_db()
            watch_state.update(main, "one", "a.txt", (1, 2), "PENDING")
            watch_state.update(main, "one", "a.txt", (1, 2), "RUNNING")
            watch_state.update(main, "two", "a.txt", (1, 2), "DONE", 3)
            with main.connect() as db:
                rows = db.execute("SELECT session,state FROM watch_items ORDER BY session").fetchall()
            self.assertEqual([tuple(row) for row in rows], [("one", "RUNNING"), ("two", "DONE")])

    def test_corrupt_office_file_is_failed(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(main, "DB_PATH", Path(temp) / "db.sqlite"):
            main.init_db()
            path = Path(temp) / "broken.docx"
            path.write_bytes(b"not a zip")
            self.assertFalse(main.scan(path.parent, main.load_config(), [path]))
            with main.connect() as db:
                self.assertEqual(db.execute("SELECT status FROM classifications").fetchone()[0], "FAILED")

    def test_mixed_titles_and_unsupported_quote_require_review(self):
        text = "업무 보고서\n업무 진행 상황을 정리한다.\n계약서\n당사자는 의무에 합의하고 서명한다."
        result = main.ModelResult("업무자료", .99, "근거", "업무 진행 상황")
        _, _, _, analysis = policy.combine([(0, text, result)], False, {}, .9)
        self.assertIn("서로 다른 문서 제목 혼합 확인", analysis["flags"])
        self.assertNotIn("인용 근거만으로 분류 목적 확인 필요", analysis["flags"])
        self.assertGreaterEqual(len(analysis["evidence_spans"]), 2)

    def test_receipt_issued_in_spreadsheet_hint(self):
        text = "[시트] Sheet\n택배 발송 매출전표\n운임 4,800원. 현금영수증 발급 완료."
        self.assertEqual(policy.primary_hint(text), "영수증")

    def test_technical_changeset_requires_title_and_support(self):
        text = "서비스 변경 묶음\n서버 API와 DB 마이그레이션을 수정했습니다."
        self.assertEqual(policy.primary_hint(text), "업무자료")
        self.assertTrue(policy.rule_spans("업무자료", text))
        self.assertNotEqual(policy.primary_hint("개인 일상\n주말에 친구와 변경 사항을 이야기했습니다."), "업무자료")

    def test_ocr_requires_original_check(self):
        import pymupdf
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "scan.pdf"
            with pymupdf.open() as doc:
                doc.new_page()
                doc.save(path)
            _, info = document_extract.pdf_document(path, {"ocr_enabled": True, "ocr_max_pages": 1},
                                                     lambda *args, **kwargs: [(0, "카드 결제 완료 금액 35000원")])
            self.assertIn("OCR 원문 대조 필요", info["issues"])

    def test_same_name_reuses_analysis_but_records_both_paths(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(main, "DB_PATH", Path(temp) / "db.sqlite"):
            root = Path(temp)
            paths = [root / name / "same.txt" for name in ("a", "b")]
            for path in paths:
                path.parent.mkdir()
                path.write_text("동일 내용", encoding="utf-8")
            main.init_db()
            config = main.load_config()
            with patch.object(main, "classify_with_fallback", return_value=(("기타 문서", .95, "확인"), config)) as classify:
                for path in paths: main.scan(root, config, [path])
            self.assertEqual(classify.call_count, 1)
            with main.connect() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM classifications").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
