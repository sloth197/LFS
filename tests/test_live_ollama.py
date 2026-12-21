import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main


@unittest.skipUnless(os.environ.get("LFS_LIVE_OLLAMA") == "1", "실제 Ollama 테스트는 명시적으로 실행합니다.")
class LiveOllamaTests(unittest.TestCase):
    def test_real_classification_and_copy(self):
        config = main.load_config()
        config.update(cache_text=False, fallback_model="", skip_completed=True)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(main, "DB_PATH", root / "test.db"):
                main.init_db()
                samples = [
                    ("receipt.txt", "현금영수증. 상호 행복마트. 결제 금액 35,000원. 카드 결제 완료.", "영수증"),
                    ("contract.txt", "근로계약서. 사용자와 근로자는 근로 시간과 임금에 합의하고 서명한다.", "계약서"),
                    ("study.txt", "파이썬 학습 노트. 반복문과 리스트 사용법을 공부하고 실습한다.", "학습"),
                ]
                paths = []
                for name, content, expected in samples:
                    path = root / name
                    path.write_text(content, encoding="utf-8")
                    paths.append(path)
                completed = main.scan(root, config, paths)
                self.assertEqual(len(completed), len(samples))
                with main.connect() as db:
                    rows = db.execute("SELECT id,category,confidence FROM classifications ORDER BY id").fetchall()
                for row, (_, _, expected) in zip(rows, samples):
                    print(f"실제 모델 결과 {row['id']}: {row['category']} ({row['confidence']:.2f}), 기대 {expected}")
                    self.assertEqual(row["category"], expected)
                self.assertTrue(main.approve([rows[0]["id"]], root / "output"))
                main.undo(rows[0]["id"])
