import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
import gui
import main
import gui_tools


class GuiTests(unittest.TestCase):
    def test_results_page_filters(self):
        with main.connect() as db:
            db.executemany("""INSERT INTO classifications
                (source_path,file_hash,category,confidence,status,processed_at) VALUES (?,?,?,?,?,?)""",
                [("a.txt","a","업무자료",.95,"CLASSIFIED","2026-01-01"),
                 ("b.txt","b","계약서",.8,"REVIEW_REQUIRED","2026-01-02")])
        self.window.nav.setCurrentRow(1)
        self.assertEqual(self.window.result_table.rowCount(), 1)
        self.window.result_tabs.setCurrentIndex(1)
        self.window.result_search.setText("b.txt")
        self.assertEqual(self.window.result_table.rowCount(), 1)
        self.window.result_search.setText("missing")
        self.assertEqual(self.window.result_table.rowCount(), 0)

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        config = root / "config.json"
        config.write_text(main.CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        for module, name, value in (
            (main, "DB_PATH", root / "db.sqlite"),
            (gui, "DB_PATH", root / "db.sqlite"),
            (gui, "CONFIG_PATH", config),
            (gui, "GUI_SETTINGS_PATH", root / "settings.json"),
        ):
            p = patch.object(module, name, value)
            p.start()
            self.addCleanup(p.stop)
        main.init_db()
        self.window = gui.SorterWindow()
        self.window.service_timer.stop()
        self.window.watch_timer.stop()
        self.addCleanup(self.window.close)

    def test_empty_dashboard_and_settings(self):
        self.window.refresh()
        self.assertEqual(self.window.table.rowCount(), 0)
        self.window.change_page(2)
        self.window.ocr_check.setChecked(False)
        self.window.ocr_pages.setValue(12)
        self.window.save_settings_page()
        import json
        saved = json.loads(gui.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertFalse(saved["ocr_enabled"])
        self.assertEqual(saved["ocr_max_pages"], 12)

    def test_watch_initially_stopped(self):
        self.assertIn("중지", self.window.watch_label.text())
        self.assertIsNone(self.window.watch_process)

    def test_maximize_restore_and_compact_layout(self):
        self.window.show()
        self.app.processEvents()
        self.window.title_bar.maximize_button.click()
        self.app.processEvents()
        self.assertTrue(self.window.isMaximized())
        self.window.title_bar.maximize_button.click()
        self.app.processEvents()
        self.assertFalse(self.window.isMaximized())
        self.window.resize(800, 560)
        self.app.processEvents()
        self.assertLess(self.window.width(), 1000)
        self.assertTrue(self.window._compact)
        self.assertEqual(self.window.side_nav.width(), 150)

    def test_operations_dialogs(self):
        category = gui_tools.CategoryDialog(main.load_config(), set(), self.window)
        self.assertGreater(category.table.rowCount(), 0)
        category.save()
        self.assertIsNotNone(category.result_config)
        audit = gui_tools.AuditDialog(main, self.window)
        self.assertIn("정상", audit.findChild(gui.QLabel).text())
        category.deleteLater(); audit.deleteLater()


if __name__ == "__main__":
    unittest.main()
