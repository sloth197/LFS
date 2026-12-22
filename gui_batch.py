"""GUI controls for persistent batches and business operations."""
import codecs
import json
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox
import audit_chain
import batch_queue
import copy_jobs
import gui_tools
import main as engine
import runtime


class BatchControls:
    def scan(self):
        if self.scan_process and self.scan_process.state() != QProcess.NotRunning:
            if getattr(self, "queue_id", None):
                self.scan_button.setEnabled(False)
                self.run_cli(["queue", "pause", "--job", self.queue_id])
                self.statusBar().showMessage("현재 파일 처리 후 일시정지합니다.")
            return
        if self.watch_process and self.watch_process.poll() is None:
            return QMessageBox.information(self, "알림", "감시를 중지한 후 일괄 스캔을 시작하세요.")
        if not self.folders_separate(): return
        folder = Path(self.path_edits[0].text())
        if not folder.is_dir(): return QMessageBox.warning(self, "알림", "입력 폴더를 확인하세요.")
        self.save_settings()
        self.start_batch(["queue", "start", "--input", str(folder.resolve())])

    def start_batch(self, args, job=None):
        if self.watch_process and self.watch_process.poll() is None:
            return QMessageBox.information(self, "알림", "감시를 중지한 후 대기열 작업을 시작하세요.")
        if self.scan_process and self.scan_process.state() != QProcess.NotRunning:
            return QMessageBox.information(self, "알림", "현재 작업을 먼저 일시정지하세요.")
        self.queue_id, self.scan_done, self.scan_total = job, 0, 0
        self.queue_buffer = ""
        self.queue_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.scan_cancelled = False
        import time
        self.scan_title_time = time.monotonic()
        self.progress_title.setText("작업 준비 중")
        self.progress_count.setText("처리 파일: 0 / 0"); self.progress_bar.setValue(0)
        self.progress_current.setText("파일 목록과 해시 확인 중")
        process = QProcess(self); self.scan_process = process
        command = runtime.cli_command(args)
        process.setProgram(command[0])
        process.setWorkingDirectory(str(engine.ROOT))
        process.setArguments(command[1:])
        process.readyReadStandardOutput.connect(self.scan_output)
        process.readyReadStandardError.connect(self.scan_output)
        process.errorOccurred.connect(self.scan_error)
        process.finished.connect(self.scan_finished)
        self.scan_button.setText("일시정지"); self.scan_button.setEnabled(False)
        process.start()

    def scan_output(self):
        if not self.scan_process: return
        self.queue_buffer += self.queue_decoder.decode(bytes(self.scan_process.readAllStandardOutput()))
        error = bytes(self.scan_process.readAllStandardError()).decode("utf-8", errors="replace")
        if error: self.statusBar().showMessage(error[-220:])
        lines = self.queue_buffer.split("\n"); self.queue_buffer = lines.pop()
        for line in lines:
            line = line.strip()
            if line.startswith("QUEUE_ID "):
                self.queue_id = line.split()[1]
                self.refresh()
            elif line.startswith("QUEUE_PROGRESS "):
                _, done, total = line.split()
                self.scan_button.setEnabled(True)
                self.scan_done, self.scan_total = int(done), int(total)
                self.progress_title.setText("분류 진행 중")
                self.progress_count.setText(f"처리 파일: {done} / {total}")
                self.progress_bar.setValue(int(100*self.scan_done/self.scan_total) if self.scan_total else 0)
                self.refresh()
            elif line.startswith("분석 중:"):
                self.progress_current.setText("현재 처리 파일: " + line.split(":", 1)[1].strip())
                self.refresh()
            elif line and not line.startswith("건너뜀("):
                self.statusBar().showMessage(line[-220:])

    def scan_error(self, error):
        if error == QProcess.FailedToStart and self.scan_process:
            self.statusBar().showMessage(self.scan_process.errorString())
            self.scan_process.deleteLater(); self.scan_process = None
            self.scan_button.setEnabled(True); self.scan_button.setText("스캔 시작")

    def scan_finished(self, code, status):
        self.scan_output()
        process = self.scan_process
        if not process: return
        job = next((j for j in batch_queue.jobs(engine) if j["id"] == self.queue_id), None)
        state = job["state"] if job else "UNKNOWN"
        titles = {"COMPLETED": "스캔 완료", "PAUSED": "일시정지됨", "COMPLETED_WITH_ERRORS": "일부 실패"}
        self.progress_title.setText(titles.get(state, "작업 종료"))
        self.progress_current.setText("작업 상태: " + state)
        self.scan_button.setEnabled(True); self.scan_button.setText("스캔 시작")
        self.statusBar().showMessage(titles.get(state, "작업 목록에서 상태를 확인하세요."))
        process.deleteLater(); self.scan_process = None; self.refresh()

    def queue_dialog(self):
        jobs = batch_queue.jobs(engine)
        if not jobs: return QMessageBox.information(self, "작업 대기열", "저장된 작업이 없습니다.")
        choices = [f"{j['id']} | {j['state']} | {j['finished']}/{j['total']} | 실패 {j['failed']}" for j in jobs]
        choice, ok = QInputDialog.getItem(self, "작업 대기열", "작업 선택", choices, 0, False)
        if not ok: return
        job = jobs[choices.index(choice)]
        action, ok = QInputDialog.getItem(self, "작업 대기열", "작업 선택", ["상세 보기", "재개", "일시정지", "실패 재시도"], 0, False)
        if not ok: return
        if action == "상세 보기":
            with self.db() as db:
                rows = db.execute("SELECT state,attempts,seconds,error,path FROM batch_items WHERE job_id=? ORDER BY path",
                                  (job["id"],)).fetchall()
            box = QMessageBox(self); box.setWindowTitle("작업 상세")
            box.setText(f"파일 {len(rows)}개 · 상세 정보에서 상태와 실패 원인을 확인하세요.")
            box.setDetailedText("\n".join(f"{r['state']} | 시도 {r['attempts']} | {r['seconds']}초 | {r['error'] or ''} | {r['path']}" for r in rows))
            box.exec()
        elif action == "일시정지": self.run_cli(["queue", "pause", "--job", job["id"]])
        elif action == "재개": self.start_batch(["queue", "resume", "--job", job["id"]], job["id"])
        elif QMessageBox.question(self, "재시도", "실패 파일의 현재 내용을 다시 확인하고 재시도할까요?") == QMessageBox.Yes:
            self.start_batch(["queue", "retry", "--job", job["id"], "--refresh"], job["id"])

    def category_dialog(self):
        with self.db() as db:
            used = {r[0] for r in db.execute("SELECT DISTINCT category FROM classifications WHERE category IS NOT NULL")}
        dialog = gui_tools.CategoryDialog(engine.load_config(), used, self)
        if dialog.exec() != dialog.Accepted: return
        current = engine.load_config()
        for key in ("categories", "category_rules", "review_categories"): current[key] = dialog.result_config[key]
        engine.atomic_write(engine.CONFIG_PATH, json.dumps(current, ensure_ascii=False, indent=2))
        self.config = current
        with engine.connect() as db:
            engine.audit(db, None, "CATEGORY_POLICY_UPDATED", categories=current["categories"])
        self.statusBar().showMessage("카테고리 기준을 저장했습니다. 진행 중 작업은 설정 변경 시 멈춥니다.")

    def operations_dialog(self):
        actions = ["작업 대기열", "카테고리 기준", "암호화 백업", "백업 복구", "감사 기록"]
        choice, ok = QInputDialog.getItem(self, "운영 도구", "기능 선택", actions, 0, False)
        if not ok: return
        if choice == actions[0]: self.queue_dialog()
        elif choice == actions[1]: self.category_dialog()
        elif choice == actions[2]:
            default = "LFS_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".lfsbak"
            path, _ = QFileDialog.getSaveFileName(self, "암호화 백업 저장", default, "LFS 백업 (*.lfsbak)")
            if path: self.run_cli(["backup", "--output", path])
        elif choice == actions[3]:
            path, _ = QFileDialog.getOpenFileName(self, "백업 선택", "", "LFS 백업 (*.lfsbak)")
            if not path: return
            parent = QFileDialog.getExistingDirectory(self, "새 복구 폴더의 상위 폴더 선택")
            if not parent: return
            name, ok = QInputDialog.getText(self, "복구 폴더", "새 폴더 이름")
            if not ok or not name or Path(name).name != name or name in {".", ".."}: return
            self.run_cli(["restore", "--backup", path, "--target", str(Path(parent) / name)])
        else: gui_tools.AuditDialog(engine, self).exec()
