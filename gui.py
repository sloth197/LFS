import json
import sqlite3
import subprocess
import sys
import os
import shutil
import urllib.request
import uuid
from datetime import datetime, timezone
from contextlib import closing
from main import init_db, atomic_write
import main as engine
import copy_jobs
import runtime
from pathlib import Path

from gui_batch import BatchControls
from gui_results import ResultsPage
from PySide6.QtCore import Qt, QTimer, QProcess, QEvent
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QInputDialog,
    QPushButton, QSplitter, QStatusBar, QTableWidget, QTableWidgetItem, QDialog,
    QTextEdit, QTabWidget, QVBoxLayout, QWidget, QComboBox, QProgressBar, QSpinBox, QCheckBox, QSizePolicy, QSizeGrip
)

ROOT = runtime.STATE
DB_PATH = ROOT / "data" / "aisorter.db"
CONFIG_PATH = ROOT / "config.json"
GUI_SETTINGS_PATH = ROOT / "data" / "gui_settings.json"


class ClassicTitleBar(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.parent_window = parent
        self.drag_pos = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(22)
        self.setStyleSheet("background:#000080;color:#ffffff;font-weight:bold;")
        layout = QHBoxLayout(self); layout.setContentsMargins(3, 1, 3, 1); layout.setSpacing(2)
        label = QLabel("📁  LLM File Sorter"); label.setStyleSheet("color:#ffffff;font-weight:bold;")
        layout.addWidget(label); layout.addStretch()
        for text, slot in [("_", parent.showMinimized), ("□", parent.toggle_maximized), ("×", parent.close)]:
            button = QPushButton(text); button.setFixedSize(21, 19)
            button.setStyleSheet("""
                QPushButton { background: #c0c0c0; color: #000000; border: 2px solid;
                    border-color: #ffffff #404040 #404040 #ffffff; padding: 0; }
                QPushButton:pressed { border-color: #404040 #ffffff #ffffff #404040; }
            """)
            button.clicked.connect(slot); layout.addWidget(button)
            if text == "□":
                self.maximize_button = button
                button.setToolTip("최대화")

    def update_window_state(self):
        self.maximize_button.setText("▣" if self.parent_window.isMaximized() else "□")
        self.maximize_button.setToolTip("이전 크기로 복원" if self.parent_window.isMaximized() else "최대화")

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_pos = None
            self.parent_window.toggle_maximized()
            event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_pos = event.globalPosition().toPoint() - self.parent_window.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self.drag_pos is not None and event.buttons() & Qt.LeftButton and not self.parent_window.isMaximized():
            self.parent_window.move(event.globalPosition().toPoint() - self.drag_pos)

    def mouseReleaseEvent(self, event):
        self.drag_pos = None


class SorterWindow(ResultsPage, BatchControls, QMainWindow):
    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event):
        if event.type() == QEvent.WindowStateChange and hasattr(self, "title_bar"):
            self.title_bar.update_window_state()
        super().changeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if all(hasattr(self, name) for name in ("side_nav", "path_grid", "services_layout")):
            compact = event.size().width() < 1000
            if getattr(self, "_compact", None) != compact:
                self._compact = compact
                self.side_nav.setFixedWidth(150 if compact else 220)
                self.path_grid.removeItem(self.services_layout)
                if compact:
                    self.path_grid.addLayout(self.services_layout, 3, 0, 1, 3)
                else:
                    self.path_grid.addLayout(self.services_layout, 0, 3, 3, 1)

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32" and not self.isMaximized() and not self.isFullScreen():
            import ctypes
            from ctypes import wintypes
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0084:  # WM_NCHITTEST
                point = self.mapFromGlobal(QCursor.pos())
                x, y, w, h, edge = point.x(), point.y(), self.width(), self.height(), 7
                left, right = 0 <= x < edge, w - edge <= x < w
                top, bottom = 0 <= y < edge, h - edge <= y < h
                if left and top: return True, 13
                if right and top: return True, 14
                if left and bottom: return True, 16
                if right and bottom: return True, 17
                if left: return True, 10
                if right: return True, 11
                if top: return True, 12
                if bottom: return True, 15
        return super().nativeEvent(event_type, message)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("LFS - LLM File Sorter")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setMinimumSize(760, 520)
        self.resize(1024, 768)
        self.config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.watch_process = None
        self.scan_process = None
        self.action_process = None
        self.gui_settings = json.loads(GUI_SETTINGS_PATH.read_text(encoding="utf-8")) if GUI_SETTINGS_PATH.exists() else {}
        self.setStyleSheet("""
            QWidget { font-family: 'Tahoma'; font-size: 13px; color: #000000; }
            QMainWindow { background: #c0c0c0; }
            QFrame#card { background: #c0c0c0; border: 2px solid; border-color: #ffffff #808080 #808080 #ffffff; border-radius: 0px; }
            QPushButton { padding: 6px 12px; border: 2px solid; border-color: #ffffff #404040 #404040 #ffffff; border-radius: 0px; background: #c0c0c0; color: #000000; }
            QPushButton:pressed { border-color: #404040 #ffffff #ffffff #404040; }
            QPushButton#primary { background: #000080; color: white; border-color: #ffffff #404040 #404040 #ffffff; font-weight: bold; }
            QLineEdit { padding: 5px; border: 2px solid; border-color: #808080 #ffffff #ffffff #808080; border-radius: 0px; background: white; color: #000000; }
            QComboBox { padding: 4px; border: 2px solid; border-color: #808080 #ffffff #ffffff #808080; border-radius: 0px; background: white; color: #000000; }
            QComboBox QAbstractItemView { background: white; color: #000000; selection-background-color: #000080; selection-color: white; border: 1px solid #808080; }
            QProgressBar { min-height: 20px; border: 2px solid; border-color: #808080 #ffffff #ffffff #808080; background: #ffffff; color: #000000; text-align: center; }
            QProgressBar::chunk { background: #000080; border: 1px solid #c0c0c0; margin: 1px; }
            QTableWidget { background: white; color: #000000; border: 2px solid; border-color: #808080 #ffffff #ffffff #808080; gridline-color: #c0c0c0; selection-background-color: #000080; selection-color: white; }
            QTableWidget QTableCornerButton::section { background: #c0c0c0; border: 1px solid #808080; }
            QScrollBar:vertical, QScrollBar:horizontal { background: #ffffff; border: 1px solid #808080; }
            QScrollBar:vertical { width: 16px; }
            QScrollBar:horizontal { height: 16px; }
            QScrollBar::handle:vertical { min-height: 24px; background: #c0c0c0; border: 2px solid; border-color: #ffffff #404040 #404040 #ffffff; }
            QScrollBar::handle:horizontal { min-width: 24px; background: #c0c0c0; border: 2px solid; border-color: #ffffff #404040 #404040 #ffffff; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { background: #c0c0c0; border: 1px solid #808080; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 16px; }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 16px; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical, QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: #ffffff; }
            QHeaderView::section { background: #c0c0c0; color: #000000; padding: 5px; border: 1px solid #808080; font-weight: bold; }
            QTextEdit { background: white; color: #000000; border: 2px solid; border-color: #808080 #ffffff #ffffff #808080; }
            QListWidget { background: #c0c0c0; color: #000000; border: 2px solid; border-color: #808080 #ffffff #ffffff #808080; }
            QListWidget::item { padding: 8px 6px; }
            QListWidget::item:selected { background: #000080; color: white; }
            QStatusBar { background: #c0c0c0; border: none; }
            QStatusBar::item { border: none; }
            QTabWidget::pane { background: #c0c0c0; border: 1px solid #808080; }
            QTabBar { background: #c0c0c0; }
            QTabBar::tab { background: #c0c0c0; color: #153d70; border: 1px solid #808080; padding: 6px 10px; }
            QTabBar::tab:selected { background: #e0e0e0; color: #000080; border-bottom: 2px solid #000080; }
            QTabBar::tab:hover { background: #d0d0d0; }
            QSplitter::handle { background: #c0c0c0; border: none; }
            QSplitter::handle:hover { background: #a8b8cc; }
            QSpinBox { background: #ffffff; color: #000000; border: 2px solid; border-color: #808080 #ffffff #ffffff #808080; padding: 4px; }
            QSpinBox::up-button, QSpinBox::down-button { background: #c0c0c0; border: 1px solid #808080; width: 18px; }
            QCheckBox { color: #000000; background: transparent; spacing: 6px; }
            QCheckBox::indicator { width: 14px; height: 14px; background: #ffffff; border: 1px solid #808080; }
            QCheckBox::indicator:checked { background: #000080; border: 2px solid #ffffff; }
            QCheckBox::indicator:disabled { background: #d0d0d0; border: 1px solid #999999; }
            QStatusBar QSizeGrip { background: transparent; border: none; image: none; }
            QDialog { background: #c0c0c0; color: #000000; }
            QDialog QLabel { color: #000000; }
            QWidget#windowRoot { background: #c0c0c0; border: 2px solid; border-color: #ffffff #404040 #404040 #ffffff; }
        """)
        self.build_ui()
        QTimer.singleShot(0, self.refresh)
        QTimer.singleShot(0, self.check_recovery)
        QTimer.singleShot(100, self.update_services)
        self.service_timer = QTimer(self)
        self.service_timer.timeout.connect(self.update_services)
        self.service_timer.start(5000)
        self.watch_timer = QTimer(self); self.watch_timer.timeout.connect(self.check_watch); self.watch_timer.start(2000)
        self.progress_timer = QTimer(self); self.progress_timer.timeout.connect(self.update_progress_time); self.progress_timer.start(1000)
        self.last_db_state = None

    def card(self, layout):
        frame = QFrame(); frame.setObjectName("card"); frame.setLayout(layout); return frame

    def build_ui(self):
        root = QWidget(); root.setObjectName("windowRoot"); outer = QVBoxLayout(root); outer.setContentsMargins(2, 2, 2, 2); outer.setSpacing(0)
        self.title_bar = ClassicTitleBar(self)
        outer.addWidget(self.title_bar)
        body = QWidget(); body_layout = QHBoxLayout(body); body_layout.setContentsMargins(12, 12, 12, 12)
        nav = QFrame(); self.side_nav = nav; nav.setFixedWidth(220); nav.setObjectName("card"); nav_layout = QVBoxLayout(nav)
        title = QLabel("📁  LFS"); title.setStyleSheet("font-size:18px;font-weight:bold;color:#153d70;padding:12px")
        title.setToolTip("LFS - LLM File Sorter")
        nav_layout.addWidget(title)
        self.nav = QListWidget(); self.nav.addItems(["⌂  대시보드", "▤  분류 결과", "⚙  설정"]); self.nav.setCurrentRow(0); self.nav.currentRowChanged.connect(self.change_page)
        nav_layout.addWidget(self.nav); nav_layout.addStretch(); body_layout.addWidget(nav)

        content = QWidget(); main = QVBoxLayout(content); main.setContentsMargins(12, 0, 0, 0)
        header = QHBoxLayout(); h = QLabel("LFS"); h.setStyleSheet("font-size:25px;font-weight:bold;color:#153d70")
        self.watch_label = QLabel("●  감시 중지"); self.watch_label.setStyleSheet("color:#006000;background:#c0c0c0;border:2px solid;border-color:#808080 #ffffff #ffffff #808080;padding:4px 10px;font-weight:bold")
        header.addWidget(h); header.addWidget(self.watch_label); header.addStretch(); main.addLayout(header)
        refresh_icon = QPushButton("↻")
        refresh_icon.setToolTip("현재 작업과 서비스 상태 새로고침")
        refresh_icon.setFixedSize(34, 30)
        refresh_icon.clicked.connect(self.refresh_dashboard)
        header.addWidget(refresh_icon)

        paths = QGridLayout(); self.path_grid = paths
        self.path_edits = []
        default_output = (Path.home() / "Documents" / "LFS-정리된파일") if runtime.FROZEN else ROOT / "정리된파일"
        defaults = [self.gui_settings.get("input_dir", str(Path.home()/"Downloads")), self.gui_settings.get("staging_dir", str(ROOT/"data"/"text_cache")), self.gui_settings.get("output_dir", str(default_output))]
        for row, label, default in [(0,"감시할 다운로드 폴더",defaults[0]),(1,"텍스트 캐시 폴더",defaults[1]),(2,"분류 저장 폴더",defaults[2])]:
            paths.addWidget(QLabel(label), row, 0); edit = QLineEdit(default); self.path_edits.append(edit); paths.addWidget(edit,row,1)
            button = QPushButton("폴더 선택"); button.clicked.connect(lambda _, e=edit: self.choose_folder(e)); paths.addWidget(button,row,2)
        services = QVBoxLayout(); self.services_layout = services; self.ollama_label = QLabel(); self.tesseract_label = QLabel(); self.ollama_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter); self.tesseract_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter); services.addWidget(self.ollama_label); services.addWidget(self.tesseract_label)
        model_row = QHBoxLayout(); model_row.addWidget(QLabel("사용 모델:")); self.model_combo = QComboBox(); self.model_combo.addItem(self.config.get("ollama_model", "qwen3:4b"), self.config.get("ollama_model", "qwen3:4b")); QTimer.singleShot(150, self.load_models); self.model_combo.currentIndexChanged.connect(self.model_changed); self.model_combo.setToolTip("선택한 Ollama 모델을 분류에 사용합니다."); model_row.addWidget(self.model_combo, 1)
        services.addLayout(model_row); paths.addLayout(services,0,3,3,1)
        main.addWidget(self.card(paths))

        progress_layout = QGridLayout()
        self.progress_title = QLabel("스캔 대기 중")
        self.progress_title.setStyleSheet("font-size:18px;font-weight:bold;color:#000080")
        self.progress_current = QLabel("현재 처리 파일: -")
        self.progress_count = QLabel("처리 파일: 0 / 0")
        self.progress_bar = QProgressBar(); self.progress_bar.setFixedHeight(22); self.progress_bar.setRange(0, 100); self.progress_bar.setValue(0); self.progress_bar.setTextVisible(False)
        self.progress_elapsed = QLabel("경과 시간: -   예상 남은 시간: -")
        progress_layout.addWidget(self.progress_title, 0, 0); progress_layout.addWidget(self.progress_count, 0, 1); progress_layout.addWidget(self.progress_bar, 1, 0, 1, 2); progress_layout.addWidget(self.progress_current, 2, 0); progress_layout.addWidget(self.progress_elapsed, 2, 1)
        main.addWidget(self.card(progress_layout))

        stats = QHBoxLayout(); self.stat_labels = {}
        for key, text, color in [("DONE","처리 완료","blue"),("REVIEW","검토 필요","#b36b00"),("REMAINING","남은 파일","purple")]:
            box = QVBoxLayout(); box.addWidget(QLabel(text))
            value = QLabel("0"); value.setStyleSheet(f"font-size:24px;font-weight:bold;color:{color}")
            box.addWidget(value); self.stat_labels[key] = value
            stats.addWidget(self.card(box))
        main.addLayout(stats)
        main.addWidget(QLabel("현재 작업 파일"))
        self.table = QTableWidget(0, 5)
        self.table.verticalHeader().setStyleSheet(
            "QHeaderView { background: #c0c0c0; } QHeaderView::section { background: #c0c0c0; color: #000000; }")
        self.table.setHorizontalHeaderLabels(["ID", "파일명", "AI 분류", "상태", "처리시간"])
        self.table.setColumnHidden(0, True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(1, 300); self.table.setColumnWidth(2, 120); self.table.setColumnWidth(3, 110)
        main.addWidget(self.table, 1)
        actions = QHBoxLayout(); self.refresh_button = QPushButton("새로고침"); self.refresh_button.setToolTip("분류 결과를 다시 읽습니다."); self.refresh_button.clicked.connect(self.refresh); self.scan_button = QPushButton("스캔 시작"); self.scan_button.setObjectName("primary"); self.scan_button.setToolTip("감시 폴더의 새 파일을 즉시 분석합니다."); self.scan_button.clicked.connect(self.scan); self.watch_button = QPushButton("감시 시작"); self.watch_button.setToolTip("다운로드 폴더 감시를 켜거나 끕니다."); self.watch_button.clicked.connect(self.toggle_watch); revise = QPushButton("분류 수정"); revise.setToolTip("선택한 파일의 카테고리를 바꿉니다."); revise.clicked.connect(self.revise); approve = QPushButton("선택 승인"); approve.setObjectName("primary"); approve.setToolTip("선택 파일을 지정 저장 폴더로 복사합니다."); approve.clicked.connect(self.approve); undo = QPushButton("되돌리기"); undo.setToolTip("마지막 승인 복사를 되돌립니다."); undo.clicked.connect(self.undo); actions.addWidget(self.scan_button); actions.addWidget(self.watch_button); actions.addStretch(); actions.addWidget(revise); actions.addWidget(approve); actions.addWidget(undo)
        for button in (self.refresh_button, self.scan_button, self.watch_button, revise, approve, undo):
            button.setStyleSheet("QPushButton { padding: 6px 12px; border: 2px solid; border-radius: 0px; border-color: #ffffff #404040 #404040 #ffffff; background: #c0c0c0; color: #000000; font-weight: normal; } QPushButton:pressed { border-color: #404040 #ffffff #ffffff #404040; background: #c0c0c0; font-weight: normal; }")
        main.addLayout(actions)
        self.dashboard_content = content
        body_layout.addWidget(content,1)
        self.results_panel = self.build_results_page(); self.results_panel.hide(); body_layout.addWidget(self.results_panel,1)
        self.settings_panel = self.build_settings_panel(); self.settings_panel.hide(); body_layout.addWidget(self.settings_panel,1)
        outer.addWidget(body,1); self.setCentralWidget(root); self.setStatusBar(QStatusBar()); self.statusBar().showMessage("준비됨")
        self.statusBar().addPermanentWidget(QSizeGrip(self))

    def build_settings_panel(self):
        panel = QWidget(); layout = QVBoxLayout(panel); layout.setContentsMargins(12, 0, 0, 0)
        title = QLabel("⚙ 설정"); title.setStyleSheet("font-size:25px;font-weight:bold;color:#153d70"); layout.addWidget(title)
        folder_box = QGridLayout(); folder_box.addWidget(QLabel("폴더 설정"), 0, 0, 1, 3)
        for i, label in enumerate(["감시할 다운로드 폴더", "텍스트 캐시 폴더", "분류 저장 폴더"], 1):
            folder_box.addWidget(QLabel(label), i, 0); edit = QLineEdit(self.path_edits[i-1].text()); self.settings_path_edits = getattr(self, "settings_path_edits", []) + [edit]; folder_box.addWidget(edit, i, 1)
            button = QPushButton("폴더 선택"); button.clicked.connect(lambda _, e=edit: self.choose_folder(e)); folder_box.addWidget(button, i, 2)
        layout.addWidget(self.card(folder_box))
        ai = QGridLayout(); ai.addWidget(QLabel("AI 및 OCR"), 0, 0, 1, 2); ai.addWidget(QLabel("사용 모델"),1,0); self.settings_model_combo=QComboBox(); self.sync_settings_models(); ai.addWidget(self.settings_model_combo,1,1)
        ai.addWidget(QLabel("검토 기준 신뢰도"),2,0); self.threshold_spin=QSpinBox(); self.threshold_spin.setRange(50,100); self.threshold_spin.setSuffix("%"); self.threshold_spin.setValue(round(self.config.get("review_threshold",.90)*100)); ai.addWidget(self.threshold_spin,2,1)
        self.ocr_check=QCheckBox("스캔 PDF 자동 OCR 사용"); self.ocr_check.setChecked(self.config.get("ocr_enabled", True)); ai.addWidget(self.ocr_check,3,0,1,2); ai.addWidget(QLabel("OCR 최대 페이지"),4,0); self.ocr_pages=QSpinBox(); self.ocr_pages.setRange(1,50); self.ocr_pages.setValue(self.config.get("ocr_max_pages",20)); ai.addWidget(self.ocr_pages,4,1); layout.addWidget(self.card(ai))
        self.cache_check = QCheckBox("본문 텍스트를 디스크에 캐시 (민감 정보 포함)"); self.cache_check.setChecked(self.config.get("cache_text", False)); ai.addWidget(self.cache_check, 5, 0, 1, 2)
        scan = QVBoxLayout(); scan.addWidget(QLabel("스캔 동작")); self.skip_duplicate=QCheckBox("동일 이름·내용의 기존 분석 재사용"); self.skip_duplicate.setChecked(self.config.get("skip_duplicates", True)); self.skip_done=QCheckBox("이전 분류 완료 파일 건너뛰기"); self.skip_done.setChecked(self.config.get("skip_completed", True)); self.background=QCheckBox("백그라운드로 실행"); self.background.setChecked(True); self.background.setEnabled(False)
        for box in (self.skip_duplicate,self.skip_done,self.background): scan.addWidget(box)
        tools = QHBoxLayout()
        tools.addWidget(QLabel("운영 관리"))
        recovery = QPushButton("복사 복구"); recovery.clicked.connect(self.recover_copies); tools.addWidget(recovery)
        operations = QPushButton("운영 도구"); operations.clicked.connect(self.operations_dialog); tools.addWidget(operations)
        tools.addStretch()
        layout.addWidget(self.card(tools))
        layout.addWidget(self.card(scan)); layout.addStretch(); buttons=QHBoxLayout(); save=QPushButton("저장"); save.setObjectName("primary"); save.clicked.connect(self.save_settings_page); reset=QPushButton("기본값 복원"); reset.clicked.connect(self.reset_settings_page); cancel=QPushButton("취소"); cancel.clicked.connect(lambda: self.change_page(0)); buttons.addStretch(); buttons.addWidget(save); buttons.addWidget(reset); buttons.addWidget(cancel); layout.addLayout(buttons); return panel

    def change_page(self, row):
        is_settings = row == 2
        if is_settings:
            for edit, source in zip(self.settings_path_edits, self.path_edits): edit.setText(source.text())
            self.sync_settings_models()
            self.threshold_spin.setValue(round(self.config.get("review_threshold", .90)*100))
            self.cache_check.setChecked(self.config.get("cache_text", False))
            self.ocr_check.setChecked(self.config.get("ocr_enabled", True))
            self.ocr_pages.setValue(self.config.get("ocr_max_pages", 20))
            self.skip_duplicate.setChecked(self.config.get("skip_duplicates", True))
            self.skip_done.setChecked(self.config.get("skip_completed", True))
        self.dashboard_content.setVisible(row == 0); self.settings_panel.setVisible(is_settings)
        self.results_panel.setVisible(row == 1)
        if row == 1: self.refresh_results()

    def save_settings_page(self):
        self.config["review_threshold"] = self.threshold_spin.value() / 100
        self.config["cache_text"] = self.cache_check.isChecked()
        self.config["ocr_enabled"] = self.ocr_check.isChecked()
        self.config["ocr_max_pages"] = self.ocr_pages.value()
        self.config["skip_duplicates"] = self.skip_duplicate.isChecked()
        self.config["skip_completed"] = self.skip_done.isChecked()
        index = self.model_combo.findData(self.settings_model_combo.currentData())
        if index >= 0: self.model_combo.setCurrentIndex(index)
        for source, target in zip(self.settings_path_edits, self.path_edits): target.setText(source.text())
        atomic_write(CONFIG_PATH, json.dumps(self.config, ensure_ascii=False, indent=2)); self.save_settings(); self.statusBar().showMessage("설정을 저장했습니다.")

    def reset_settings_page(self):
        self.threshold_spin.setValue(90); self.ocr_pages.setValue(20); self.ocr_check.setChecked(True); self.cache_check.setChecked(False); self.skip_duplicate.setChecked(True); self.skip_done.setChecked(True); self.background.setChecked(True)

    def choose_folder(self, edit):
        folder = QFileDialog.getExistingDirectory(self, "폴더 선택", edit.text())
        if folder: edit.setText(folder)

    def sync_settings_models(self):
        self.settings_model_combo.clear()
        for i in range(self.model_combo.count()):
            self.settings_model_combo.addItem(self.model_combo.itemText(i), self.model_combo.itemData(i))
        self.settings_model_combo.setCurrentIndex(self.model_combo.currentIndex())

    def update_services(self):
        try:
            info = engine.local_ollama.request(dict(self.config, request_timeout_seconds=1), "/api/tags")
            models = {item["name"] for item in info["models"]}
            selected = self.config.get("ollama_model", "")
            ollama_ok = selected in self.config.get("allowed_local_models", []) and (selected in models or selected + ":latest" in models)
        except Exception:
            ollama_ok = False
        tesseract_ok = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists() or bool(shutil.which("tesseract"))
        ollama_dot = "#008000" if ollama_ok else "#c00000"
        tesseract_dot = "#008000" if tesseract_ok else "#c00000"
        self.ollama_label.setText(f"Ollama (AI 분석)  <span style='color:{ollama_dot}'>●</span> {('모델 준비됨' if ollama_ok else '연결 또는 모델 확인 필요')}")
        self.tesseract_label.setText(f"Tesseract OCR  <span style='color:{tesseract_dot}'>●</span> {('연결됨' if tesseract_ok else '연결 안 됨')}")
        self.ollama_label.setStyleSheet("color:#000000;font-weight:normal")
        self.tesseract_label.setStyleSheet("color:#000000;font-weight:normal")

    def load_models(self):
        current = self.config.get("ollama_model", "")
        models = []
        try:
            info = engine.local_ollama.request(dict(self.config, request_timeout_seconds=2), "/api/tags")
            models = [item["name"] for item in info["models"]]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if current and current not in models: models.insert(0, current)
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for model in dict.fromkeys(m for m in models if m in self.config.get("allowed_local_models", ["qwen3:4b"])):
            display = "Qwen3.5-9B" if "DeepSeek-V4-Pro-Qwen3.5-9B" in model else ("Qwen3-4B" if model == "qwen3:4b" else model)
            self.model_combo.addItem(display, model)
        index = max(0, self.model_combo.findData(current)); self.model_combo.setCurrentIndex(index)
        self.model_combo.blockSignals(False)
        self.sync_settings_models()

    def model_changed(self):
        model = self.model_combo.currentData()
        if not model: return
        self.config["ollama_model"] = model
        atomic_write(CONFIG_PATH, json.dumps(self.config, ensure_ascii=False, indent=2))
        self.save_settings()
        if hasattr(self, "settings_model_combo"): self.sync_settings_models()

    def save_settings(self):
        if not hasattr(self, "path_edits"): return
        cache_dir = self.path_edits[1].text()
        if cache_dir and self.config.get("cache_dir") != cache_dir:
            self.config["cache_dir"] = cache_dir
            atomic_write(CONFIG_PATH, json.dumps(self.config, ensure_ascii=False, indent=2))
        GUI_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(GUI_SETTINGS_PATH, json.dumps({"input_dir": self.path_edits[0].text(), "staging_dir": self.path_edits[1].text(), "output_dir": self.path_edits[2].text()}, ensure_ascii=False, indent=2))

    def closeEvent(self, event):
        if self.scan_process and self.scan_process.state() != QProcess.NotRunning:
            if getattr(self, "queue_id", None) and not self.action_process:
                self.run_cli(["queue", "pause", "--job", self.queue_id])
            QMessageBox.information(self, "알림", "현재 파일 처리 후 작업을 일시정지합니다. 종료 상태를 확인한 뒤 창을 닫으세요.")
            event.ignore(); return
        if self.action_process and self.action_process.state() != QProcess.NotRunning:
            QMessageBox.information(self, "알림", "파일 작업이 끝난 후 프로그램을 종료하세요.")
            event.ignore(); return
        self.save_settings()
        if self.watch_process and self.watch_process.poll() is None:
            self.watch_process.terminate()
            try: self.watch_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.watch_process.kill(); self.watch_process.wait()
        event.accept()

    def db(self):
        DB_PATH.parent.mkdir(parents=True, exist_ok=True); db = sqlite3.connect(DB_PATH); db.row_factory = sqlite3.Row; return closing(db)

    def refresh(self):
        job = getattr(self, "queue_id", None)
        with self.db() as db:
            watching = self.watch_process and self.watch_process.poll() is None
            if not job and not watching:
                active = db.execute("SELECT id FROM batch_jobs WHERE state IN ('RUNNING','PAUSING','PAUSED') ORDER BY updated_at DESC LIMIT 1").fetchone()
                if active: job = active["id"]
            if watching and getattr(self, "watch_session", None):
                rows = db.execute("""SELECT w.path,w.state,w.record_id,c.category,c.status classification_status,
                    json_extract(c.analysis_json,'$.timing.total_seconds') seconds
                    FROM watch_items w LEFT JOIN classifications c ON c.id=w.record_id
                    WHERE w.session=? ORDER BY CASE w.state WHEN 'RUNNING' THEN 0 WHEN 'PENDING' THEN 2 ELSE 1 END,w.path""",
                    (self.watch_session,)).fetchall()
            else: rows = db.execute("""SELECT i.path,i.state,i.seconds,
                (SELECT c.id FROM classifications c WHERE c.source_path=i.path AND c.file_hash=i.file_hash ORDER BY c.id DESC LIMIT 1) record_id,
                (SELECT c.category FROM classifications c WHERE c.source_path=i.path AND c.file_hash=i.file_hash ORDER BY c.id DESC LIMIT 1) category,
                (SELECT c.status FROM classifications c WHERE c.source_path=i.path AND c.file_hash=i.file_hash ORDER BY c.id DESC LIMIT 1) classification_status
                FROM batch_items i WHERE i.job_id=? ORDER BY CASE i.state WHEN 'RUNNING' THEN 0 WHEN 'PENDING' THEN 2 ELSE 1 END,i.path""", (job,)).fetchall() if job else []
        selected = {self.table.item(r, 0).text() for r in {i.row() for i in self.table.selectedItems()} if self.table.item(r, 0)}
        self.table.blockSignals(True); self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        done = review = 0
        running = None
        names = {"RUNNING":"분석 중", "PENDING":"대기", "FAILED":"실패", "DONE":"처리 완료"}
        for i, row in enumerate(rows):
            state = row["state"]
            if state == "RUNNING": running = row["path"]
            if state in {"DONE","FAILED"}: done += 1
            if state == "FAILED" or (state == "DONE" and row["classification_status"] == "REVIEW_REQUIRED"):
                review += 1
            label = "검토 필요" if state == "DONE" and row["classification_status"] == "REVIEW_REQUIRED" else names.get(state,state)
            seconds = row["seconds"]
            elapsed = f"{int(seconds)//60:02d}:{int(seconds)%60:02d}" if seconds is not None else "-"
            values = [str(row["record_id"] or ""), Path(row["path"]).name, row["category"] or "-", label, elapsed]
            for col, value in enumerate(values): self.table.setItem(i,col,QTableWidgetItem(value))
            if values[0] and values[0] in selected: self.table.selectRow(i)
        self.table.setUpdatesEnabled(True); self.table.blockSignals(False)
        self.stat_labels["DONE"].setText(str(done))
        self.stat_labels["REVIEW"].setText(str(review))
        self.stat_labels["REMAINING"].setText(str(len(rows)-done))
        if watching:
            self.progress_title.setText("폴더 감시 중")
            self.progress_count.setText(f"처리 파일: {done} / {len(rows)}")
            self.progress_bar.setValue(int(100 * done / len(rows)) if rows else 0)
            self.progress_current.setText("현재 처리 파일: " + (Path(running).name if running else "-"))
            self.progress_elapsed.setText("경과 시간: -   예상 남은 시간: -")
        if hasattr(self, "results_panel") and self.nav.currentRow() == 1: self.refresh_results()

    def refresh_dashboard(self):
        self.refresh()
        self.update_services()
        self.check_watch()
        self.statusBar().showMessage("현재 작업 정보를 새로고침했습니다.", 3000)

    def set_result_row(self, row_index, row):
        values = [row["id"], Path(row["source_path"]).name, row["category"] or "-",
                  f"{(row['confidence'] or 0):.0%}", row["status"]]
        for column, value in enumerate(values):
            self.table.setItem(row_index, column, QTableWidgetItem(str(value)))

    def selected_id(self):
        ids = self.selected_ids()
        return ids[0] if ids else None

    def selected_ids(self):
        ids = []
        for row in sorted({item.row() for item in self.table.selectedItems()}):
            item = self.table.item(row, 0)
            if item and item.text().isdigit(): ids.append(int(item.text()))
        return ids

    def show_selected(self):
        row = self.table.currentRow()
        if row < 0: return
        values = [self.table.item(row,c).text() for c in range(self.table.columnCount())]
        record_id = int(values[0]); source = None
        with self.db() as db: record = db.execute("SELECT source_path,file_hash,analysis_json,reason,error FROM classifications WHERE id=?", (record_id,)).fetchone(); source = record["source_path"] if record else None
        reason = (record["reason"] or record["error"] or "-") if record else "-"
        analysis = json.loads(record["analysis_json"] or "{}") if record else {}
        extraction = analysis.get("extraction", {})
        details = f"분석 구간: {analysis.get('segments', '-')} / PDF 페이지: {extraction.get('pages', '-')}\n"
        if extraction:
            details += f"OCR 처리: {len(extraction.get('ocr_pages', []))} / 미처리: {len(extraction.get('skipped_pages', []))}\n"
        spans = analysis.get("evidence_spans", [])
        if source and spans:
            try:
                path = Path(source)
                if path.stat().st_size <= 20 * 1024 * 1024 and engine.file_hash(path) == record["file_hash"]:
                    if path.suffix.lower() == ".pdf":
                        if extraction.get("ocr_pages"): raw = ""
                        else:
                            import pymupdf
                            with pymupdf.open(path) as doc: raw = "\n".join(page.get_text() for page in doc)
                    else: raw = engine.extract_text(path, self.config)
                    excerpts = [raw[a:b][:160] for a, b in spans[:3] if 0 <= a < b <= len(raw)]
                    if excerpts: details += "원문 근거\n" + "\n".join(excerpts) + "\n"
            except (OSError, ValueError, RuntimeError, ImportError):
                details += "원문 근거 미리보기를 확인할 수 없습니다.\n"
        content = ""
        preview_status = values[4]
        if source and Path(source).exists():
            try:
                source_path = Path(source)
                if preview_status == "FAILED":
                    content = "(분류에 실패한 파일입니다. 본문 미리보기를 생략합니다.)"
                elif source_path.suffix.lower() == ".pdf":
                    import pymupdf
                    with pymupdf.open(source_path) as document:
                        content = "\n".join(document[i].get_text() for i in range(min(3, len(document))))[:3000]
                    if not content.strip():
                        content = "(스캔 PDF입니다. OCR은 백그라운드 분류 작업에서만 실행됩니다.)"
                else:
                    from main import extract_text
                    content = extract_text(source_path)[:800]
                if len(content) >= 800:
                    content = content[:800].rstrip() + "\n... (미리보기는 앞부분만 표시됩니다.)"
            except Exception as exc: content = f"미리보기 불가: {exc}"
        self.preview.setPlainText(content or "(추출 가능한 내용이 없습니다.)")
        self.reason_preview.setPlainText(f"파일: {values[1]}\n경로: {source or '-'}\n분류: {values[2]}\n신뢰도: {values[3]}\n상태: {values[4]}\n{details}\n분류 근거\n{reason}")

    def recover_copies(self):
        jobs = copy_jobs.pending(engine)
        if not jobs: return QMessageBox.information(self, "복사 복구", "미완료 복사 작업이 없습니다.")
        choices = [f"{r['job_id']} | {r['stage']} | {Path(r['destination']).name}" for r in jobs]
        selected, ok = QInputDialog.getItem(self, "복사 복구", "작업 선택", choices, 0, False)
        if not ok: return
        action, ok = QInputDialog.getItem(self, "복사 복구", "작업 선택", ["resume", "confirm", "abandon"], 0, False)
        if not ok: return
        if QMessageBox.question(self, "복사 복구", "선택한 작업을 실행할까요? abandon은 해당 임시 파일을 삭제합니다.") == QMessageBox.Yes:
            job = jobs[choices.index(selected)]["job_id"]
            self.run_cli(["recover", "--job", job, "--action", action])

    def check_recovery(self):
        jobs = copy_jobs.pending(engine)
        if jobs: self.statusBar().showMessage(f"미완료 복사 {len(jobs)}건이 있습니다. 복사 복구를 확인하세요.")

    def toggle_watch(self):
        if self.watch_process and self.watch_process.poll() is None:
            self.watch_process.terminate()
            try: self.watch_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.watch_process.kill(); self.watch_process.wait()
            self.watch_process = None
            self.watch_button.setText("감시 시작"); self.watch_label.setText("●  감시 중지")
            self.reset_watch_display()
            self.statusBar().showMessage("폴더 감시를 중지했습니다.")
        else:
            if self.scan_process and self.scan_process.state() != QProcess.NotRunning:
                return QMessageBox.information(self, "알림", "대기열 작업을 일시정지한 후 감시를 시작하세요.")
            if not self.folders_separate(): return
            if not Path(self.path_edits[0].text()).is_dir():
                return QMessageBox.warning(self, "알림", "감시 폴더를 확인하세요.")
            self.save_settings()
            log_dir = ROOT / "data"; log_dir.mkdir(parents=True, exist_ok=True)
            self.queue_id = None
            self.watch_session = uuid.uuid4().hex
            try:
                with (log_dir / "watch.log").open("ab") as log:
                    self.watch_process = subprocess.Popen(runtime.cli_command(["watch", "--input", self.path_edits[0].text(), "--session", self.watch_session]), cwd=ROOT, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            except OSError as exc:
                return QMessageBox.warning(self, "감시 시작 실패", str(exc))
            self.watch_button.setText("감시 중지"); self.watch_label.setText("●  감시 시작 중")
            self.refresh()
            QTimer.singleShot(500, self.check_watch)

    def reset_watch_display(self):
        self.progress_title.setText("스캔 대기 중")
        self.progress_count.setText("처리 파일: 0 / 0")
        self.progress_bar.setValue(0)
        self.progress_current.setText("현재 처리 파일: -")
        self.progress_elapsed.setText("경과 시간: -   예상 남은 시간: -")
        self.refresh()

    def check_watch(self):
        if self.watch_process and self.watch_process.poll() is None:
            self.watch_label.setText("●  감시 중")
        elif self.watch_process:
            self.watch_process = None; self.watch_button.setText("감시 시작")
            self.watch_label.setText("●  감시 중지")
            self.reset_watch_display()
            self.statusBar().showMessage("감시 종료됨. data/watch.log를 확인하세요.")
        if self.watch_process:
            with self.db() as db:
                state = tuple(db.execute("SELECT COUNT(*),MAX(updated_at) FROM watch_items WHERE session=?",
                                         (self.watch_session,)).fetchone())
            if state != self.last_db_state:
                self.last_db_state = state
                self.refresh()

    def update_progress_time(self):
        if not self.scan_process or self.scan_process.state() == QProcess.NotRunning: return
        import time
        elapsed = max(0, time.monotonic() - self.scan_title_time)
        remaining = max(0, elapsed * (self.scan_total - self.scan_done) / self.scan_done) if self.scan_done else None
        estimate = f"{remaining:.0f}초" if remaining is not None else "-"
        self.progress_elapsed.setText(f"경과 시간: {elapsed:.0f}초   예상 남은 시간: {estimate}")

    def folders_separate(self):
        if not self.path_edits[0].text().strip() or not self.path_edits[2].text().strip():
            QMessageBox.warning(self, "알림", "입력 폴더와 저장 폴더를 지정하세요."); return False
        source = Path(self.path_edits[0].text()).resolve()
        target = Path(self.path_edits[2].text()).resolve()
        if source == target or source in target.parents or target in source.parents:
            QMessageBox.warning(self, "알림", "입력 폴더와 저장 폴더는 서로 분리하세요."); return False
        return True

    def run_cli(self, args):
        if self.action_process: return
        process = QProcess(self); self.action_process = process
        process.setWorkingDirectory(str(ROOT))
        command = runtime.cli_command(args)
        process.setProgram(command[0])
        process.setArguments(command[1:])
        def finish(code, status):
            message = (bytes(process.readAllStandardOutput()) + bytes(process.readAllStandardError())).decode("utf-8", errors="replace").strip()
            self.statusBar().showMessage(message[-250:] or f"작업 종료: {code}")
            self.action_process = None; process.deleteLater(); self.refresh()
            if code != 0:
                QMessageBox.warning(self, "작업 실패", message[-1000:] or f"종료 코드 {code}")
            elif args[0] in {"backup", "restore"}:
                QMessageBox.information(self, "작업 완료", message[-1000:] or "완료했습니다.")
        def failed(error):
            if error == QProcess.FailedToStart:
                self.statusBar().showMessage(process.errorString())
                self.action_process = None; process.deleteLater()
        process.finished.connect(finish); process.errorOccurred.connect(failed)
        self.statusBar().showMessage("파일 작업 중..."); process.start()

    def approve(self):
        if not self.folders_separate(): return
        record_ids = self.selected_ids()
        if not record_ids: return QMessageBox.information(self,"알림","승인할 파일을 선택하세요.")
        self.run_cli(["approve", *[str(value) for value in record_ids], "--target", self.path_edits[2].text()])

    def undo(self):
        record_id = self.selected_id()
        if record_id is not None: self.run_cli(["undo", str(record_id)])

    def delete_records(self):
        ids = self.selected_ids()
        if not ids: return QMessageBox.information(self, "알림", "삭제할 기록을 선택하세요.")
        dialog = QDialog(self); dialog.setWindowTitle("선택 기록 삭제 확인"); dialog.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog); dialog.setFixedSize(390, 150); dialog.setAttribute(Qt.WA_StyledBackground, True); dialog.setStyleSheet("QDialog { background:#c0c0c0; border:2px solid; border-color:#ffffff #404040 #404040 #ffffff; }")
        outer = QVBoxLayout(dialog); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        title = QLabel("  선택 기록 삭제 확인"); title.setFixedHeight(23); title.setStyleSheet("background:#000080;color:#ffffff;font-weight:bold;padding:2px"); outer.addWidget(title)
        title_line = QFrame(); title_line.setFrameShape(QFrame.HLine); title_line.setFrameShadow(QFrame.Sunken); outer.addWidget(title_line)
        body = QVBoxLayout(); body.setContentsMargins(16, 10, 16, 8); body.addWidget(QLabel("선택한 분류 기록을 삭제할까요?\n원본 파일은 삭제되지 않습니다."))
        buttons = QHBoxLayout(); buttons.setContentsMargins(0, 0, 8, 0); buttons.addStretch(); yes = QPushButton("예"); no = QPushButton("아니오"); yes.setFixedSize(64, 28); no.setFixedSize(64, 28); buttons.addWidget(yes); buttons.addWidget(no); body.addLayout(buttons); outer.addLayout(body)
        yes.clicked.connect(dialog.accept); no.clicked.connect(dialog.reject); dialog.exec()
        if dialog.result() == QDialog.Accepted: self.run_cli(["delete", *map(str, ids)])

    def revise(self):
        record_id = self.selected_id()
        if record_id is None: return QMessageBox.information(self,"알림","수정할 파일을 선택하세요.")
        with self.db() as db:
            row = db.execute("SELECT category FROM classifications WHERE id=?", (record_id,)).fetchone()
        categories = self.config["categories"]
        current = row["category"] if row else None
        category, accepted = QInputDialog.getItem(self, "분류 수정", "카테고리:", categories,
                                                 categories.index(current) if current in categories else 0, False)
        if accepted: self.run_cli(["revise", str(record_id), "--category", category])


if __name__ == "__main__":
    init_db()
    app = QApplication(sys.argv); window = SorterWindow(); window.show()
    if "--smoke-test" in sys.argv:
        QTimer.singleShot(1000, window.close)
    if "--scan-input" in sys.argv:
        index = sys.argv.index("--scan-input")
        if index + 1 < len(sys.argv):
            window.path_edits[0].setText(sys.argv[index + 1])
            QTimer.singleShot(300, window.scan)
    sys.exit(app.exec())
