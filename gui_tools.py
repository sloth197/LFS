"""Dialogs for category policy and audit inspection."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout)
import audit_chain
import config_policy


class CategoryDialog(QDialog):
    def __init__(self, config, used, parent=None):
        super().__init__(parent)
        self.setWindowTitle("카테고리 기준 관리")
        self.resize(760, 430)
        self.config, self.used, self.result_config = config, set(used), None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("포함·제외 기준을 작성하세요. 사용된 이름은 삭제하거나 변경할 수 없습니다."))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["카테고리", "분류 기준", "항상 검토"])
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setColumnWidth(0, 135); self.table.setColumnWidth(1, 470)
        rules = config_policy.effective_rules(config)
        for name in config["categories"]:
            self.add_row(name, rules.get(name, ""), name in config.get("review_categories", ["계약서", "취업"]))
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        for label, slot in (("추가", lambda: self.add_row("", "", True)), ("선택 삭제", self.remove),
                            ("저장", self.save), ("취소", self.reject)):
            button = QPushButton(label); button.clicked.connect(slot); buttons.addWidget(button)
        layout.addLayout(buttons)

    def add_row(self, name, rule, review):
        i = self.table.rowCount(); self.table.insertRow(i)
        self.table.setItem(i, 0, QTableWidgetItem(name)); self.table.setItem(i, 1, QTableWidgetItem(rule))
        item = QTableWidgetItem()
        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if review else Qt.Unchecked); self.table.setItem(i, 2, item)

    def remove(self):
        for row in sorted({i.row() for i in self.table.selectedItems()}, reverse=True):
            self.table.removeRow(row)

    def save(self):
        names, rules, review = [], {}, []
        try:
            for i in range(self.table.rowCount()):
                name = self.table.item(i, 0).text().strip()
                names.append(name); rules[name] = self.table.item(i, 1).text().strip()
                if self.table.item(i, 2).checkState() == Qt.Checked: review.append(name)
            config_policy.validate_categories(names, rules, review)
            if self.used - set(names): raise ValueError("이미 사용된 카테고리는 이름을 변경하거나 삭제할 수 없습니다.")
        except ValueError as exc:
            QMessageBox.warning(self, "설정 확인", str(exc)); return
        self.result_config = dict(self.config, categories=names, category_rules=rules, review_categories=review)
        self.accept()


class AuditDialog(QDialog):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setWindowTitle("감사 기록")
        self.resize(760, 460)
        layout = QVBoxLayout(self)
        with store.connect() as db:
            ok, count, bad = audit_chain.verify(db)
            rows = db.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT 200").fetchall()
        layout.addWidget(QLabel(f"무결성 {'정상' if ok else '오류'} · 전체 {count}건 · 오류 ID {bad or '-'}"))
        text = QTextEdit(); text.setReadOnly(True)
        text.setPlainText("\n".join(f"{r['id']} | {r['created_at']} | {r['actor']} | {r['event']} | {r['detail']}" for r in rows))
        layout.addWidget(text)
        close = QPushButton("닫기"); close.clicked.connect(self.accept); layout.addWidget(close)
