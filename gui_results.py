"""Full-width classification history page."""
import csv
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QInputDialog,
                               QMessageBox, QPushButton, QTabWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)


class ResultsPage:
    def build_results_page(self):
        panel = QWidget()
        layout = QVBoxLayout(panel); layout.setContentsMargins(12, 0, 0, 0)
        title = QLabel("분류 결과"); title.setStyleSheet("font-size:25px;font-weight:bold;color:#153d70")
        layout.addWidget(title)
        self.result_tabs = QTabWidget()
        self.result_tabs.addTab(QWidget(), "완료 (0)")
        self.result_tabs.addTab(QWidget(), "검토 (0)")
        self.result_tabs.addTab(QWidget(), "실패 (0)")
        # The shared search and table sit below the tab selector.
        self.result_tabs.setMaximumHeight(36)
        self.result_tabs.currentChanged.connect(self.render_results)
        layout.addWidget(self.result_tabs)
        filters = QHBoxLayout()
        filters.addWidget(QLabel("검색"))
        self.result_search = QLineEdit(); self.result_search.setPlaceholderText("파일명 또는 경로")
        self.result_search.textChanged.connect(self.render_results); filters.addWidget(self.result_search, 1)
        filters.addWidget(QLabel("카테고리"))
        self.result_category = QComboBox(); self.result_category.addItem("전체")
        self.result_category.currentIndexChanged.connect(self.render_results); filters.addWidget(self.result_category)
        refresh = QPushButton("새로고침"); refresh.clicked.connect(self.refresh_results); filters.addWidget(refresh)
        layout.addLayout(filters)
        self.result_table = QTableWidget(0, 5)
        self.result_table.verticalHeader().setStyleSheet(
            "QHeaderView { background: #c0c0c0; } QHeaderView::section { background: #c0c0c0; color: #000000; }")
        self.result_table.setHorizontalHeaderLabels(["ID", "파일명", "AI 분류", "신뢰도", "처리일"])
        self.result_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.result_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.result_table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.result_table.horizontalHeader().setStretchLastSection(True)
        self.result_table.setColumnWidth(1, 280)
        layout.addWidget(self.result_table, 1)
        buttons = QHBoxLayout(); buttons.addStretch()
        details = QPushButton("검토 사유"); details.clicked.connect(self.result_details); buttons.addWidget(details)
        revise = QPushButton("분류 수정"); revise.clicked.connect(self.result_revise); buttons.addWidget(revise)
        approve = QPushButton("선택 승인"); approve.clicked.connect(self.result_approve); buttons.addWidget(approve)
        export = QPushButton("CSV 내보내기"); export.clicked.connect(self.export_results); buttons.addWidget(export)
        back = QPushButton("대시보드로 이동"); back.clicked.connect(lambda: self.nav.setCurrentRow(0)); buttons.addWidget(back)
        layout.addLayout(buttons)
        self.result_rows, self.visible_results = [], []
        return panel

    def refresh_results(self):
        with self.db() as db:
            self.result_rows = db.execute("""SELECT id,source_path,category,confidence,status,processed_at
                FROM classifications WHERE id IN (SELECT MAX(id) FROM classifications GROUP BY source_path)
                ORDER BY id DESC""").fetchall()
        categories = sorted({r["category"] for r in self.result_rows if r["category"]})
        current = self.result_category.currentText()
        self.result_category.blockSignals(True)
        self.result_category.clear(); self.result_category.addItems(["전체", *categories])
        self.result_category.setCurrentText(current if current in categories else "전체")
        self.result_category.blockSignals(False)
        self.render_results()

    def render_results(self, *_):
        if not hasattr(self, "result_table"): return
        done = sum(r["status"] in {"CLASSIFIED", "CONFIRMED"} for r in self.result_rows)
        review = sum(r["status"] == "REVIEW_REQUIRED" for r in self.result_rows)
        failed = len(self.result_rows) - done - review
        self.result_tabs.setTabText(0, f"완료 ({done})")
        self.result_tabs.setTabText(1, f"검토 ({review})")
        self.result_tabs.setTabText(2, f"실패·기타 ({failed})")
        query = self.result_search.text().strip().casefold()
        category = self.result_category.currentText()
        tab = self.result_tabs.currentIndex()
        def matches(status):
            return (0 if status in {"CLASSIFIED", "CONFIRMED"} else 1 if status == "REVIEW_REQUIRED" else 2) == tab
        self.visible_results = [r for r in self.result_rows
            if matches(r["status"])
            and (category == "전체" or r["category"] == category)
            and (not query or query in r["source_path"].casefold())]
        self.result_table.setUpdatesEnabled(False)
        self.result_table.setRowCount(len(self.visible_results))
        for i, r in enumerate(self.visible_results):
            values = (r["id"], Path(r["source_path"]).name, r["category"] or "-",
                      f"{(r['confidence'] or 0):.0%}", r["processed_at"][:19].replace("T", " "))
            for j, value in enumerate(values):
                self.result_table.setItem(i, j, QTableWidgetItem(str(value)))
        self.result_table.setUpdatesEnabled(True)

    def result_selection(self):
        return [self.visible_results[i] for i in sorted({item.row() for item in self.result_table.selectedItems()})
                if i < len(self.visible_results)]

    def result_details(self):
        rows = self.result_selection()
        if not rows: return QMessageBox.information(self, "알림", "파일을 선택하세요.")
        with self.db() as db:
            row = db.execute("SELECT source_path,reason,error,status FROM classifications WHERE id=?", (rows[0]["id"],)).fetchone()
        if row:
            box = QMessageBox(self); box.setWindowTitle("분류 정보")
            box.setTextFormat(Qt.PlainText)
            box.setText(f"{row['source_path']}\n상태: {row['status']}\n근거: {row['reason'] or row['error'] or '-'}")
            box.exec()

    def result_revise(self):
        rows = self.result_selection()
        if len(rows) != 1: return QMessageBox.information(self, "알림", "수정할 파일 하나를 선택하세요.")
        categories = self.config["categories"]
        current = rows[0]["category"]
        category, ok = QInputDialog.getItem(self, "분류 수정", "카테고리", categories,
                                            categories.index(current) if current in categories else 0, False)
        if ok: self.run_cli(["revise", str(rows[0]["id"]), "--category", category])

    def result_approve(self):
        rows = self.result_selection()
        ids = [str(r["id"]) for r in rows if r["status"] in {"CLASSIFIED", "REVIEW_REQUIRED"}]
        if not ids or len(ids) != len(rows):
            return QMessageBox.information(self, "알림", "승인 가능한 파일을 선택하세요.")
        if not self.folders_separate(): return
        if QMessageBox.question(self, "복사 승인", f"선택한 {len(ids)}개 파일을 분류 저장 폴더에 복사할까요?") == QMessageBox.Yes:
            self.run_cli(["approve", *ids, "--target", self.path_edits[2].text()])

    def export_results(self):
        path, _ = QFileDialog.getSaveFileName(self, "검색 결과 CSV 저장", "분류결과.csv", "CSV (*.csv)")
        if not path: return
        def safe(value):
            text = str(value if value is not None else "")
            return "'" + text if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else text
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["ID", "파일명", "경로", "분류", "신뢰도", "상태", "처리일"])
                for r in self.visible_results:
                    writer.writerow(map(safe, (r["id"], Path(r["source_path"]).name, r["source_path"],
                                              r["category"], r["confidence"], r["status"], r["processed_at"])))
        except OSError as exc: QMessageBox.warning(self, "CSV 저장 실패", str(exc))
