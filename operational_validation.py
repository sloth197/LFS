"""Isolated folder-watch endurance test using generated documents only."""
import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import main

SAMPLES = [
    ("영수증", "카드 매출전표", "상호 동해문구. 승인번호 482910. 결제 금액 18,700원, 결제 완료."),
    ("업무자료", "프로젝트 운영 보고", "담당 부서가 프로젝트 일정과 후속 업무를 정리했습니다."),
    ("계약서", "시설 관리 계약서", "발주자와 수탁자는 점검 의무에 합의하고 서명한다."),
    ("학습", "SQL 학습 노트", "학습 목표는 조인 개념 이해입니다. 연습 문제를 풉니다."),
    ("기타 문서", "개인 취미 기록", "집에서 화분을 옮겼습니다. 주말에 친구들과 정원을 꾸밉니다."),
    ("취업", "채용 지원서", "지원자 학력과 경력 및 자기소개를 기록합니다."),
]


def configure(folder):
    main.CONFIG_PATH = folder / "config.json"
    main.DB_PATH = folder / "state.sqlite"
    main.init_db()


def worker(folder):
    configure(folder)
    main.watch(folder / "incoming", main.load_config(), 2, "soak")


def snapshot(folder, expected):
    with main.connect() as db:
        rows = {r["source_path"]: r for r in db.execute(
            "SELECT c.source_path,c.category,c.status FROM classifications c "
            "WHERE c.id=(SELECT MAX(x.id) FROM classifications x WHERE x.source_path=c.source_path)")}
    finished = correct = reviewed = false_pass = failed = 0
    for path, category in expected.items():
        row = rows.get(path)
        if not row: continue
        finished += 1
        correct += row["category"] == category and row["status"] in {"CLASSIFIED", "REVIEW_REQUIRED", "CONFIRMED"}
        reviewed += row["status"] == "REVIEW_REQUIRED"
        failed += row["status"] == "FAILED"
        false_pass += row["status"] == "CLASSIFIED" and row["category"] != category
    return dict(generated=len(expected), finished=finished, correct=correct,
                reviewed=reviewed, false_pass=false_pass, failed=failed, pending=len(expected)-finished)


def run(folder, hours, interval):
    if hours <= 0 or interval < 5: raise ValueError("시간은 양수, 간격은 5초 이상이어야 합니다.")
    folder.mkdir(parents=True, exist_ok=False)
    incoming = folder / "incoming"; incoming.mkdir()
    main.atomic_write(folder / "config.json", json.dumps(main.load_config(), ensure_ascii=False, indent=2))
    configure(folder)
    expected, restarts, errors = {}, 0, []
    start = time.monotonic(); duration = hours * 3600
    next_file = start; restarted_midway = False; last_report = float("-inf")
    process = None
    def launch(log):
        return subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "worker", "--folder", str(folder)],
                                stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
    def stop():
        if process and process.poll() is None:
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill(); process.wait()
    def report(state):
        data = dict(state=state, started_utc=started_utc, updated_utc=datetime.now(timezone.utc).isoformat(),
                    elapsed_seconds=round(time.monotonic()-start, 1), target_seconds=duration,
                    worker_restarts=restarts, errors=errors, **snapshot(folder, expected))
        main.atomic_write(folder / "report.json", json.dumps(data, ensure_ascii=False, indent=2))
    started_utc = datetime.now(timezone.utc).isoformat()
    with (folder / "worker.log").open("a", encoding="utf-8") as log:
        try:
            process = launch(log)
            while time.monotonic() - start < duration:
                elapsed = time.monotonic() - start
                if (folder / "STOP").exists():
                    report("STOPPED"); return
                if process.poll() is not None:
                    errors.append(f"worker exited: {process.returncode}")
                    if restarts >= 5: report("FAILED"); return
                    restarts += 1; process = launch(log)
                if not restarted_midway and elapsed >= duration / 2:
                    stop(); restarts += 1; process = launch(log); restarted_midway = True
                if time.monotonic() >= next_file:
                    category, title, body = SAMPLES[len(expected) % len(SAMPLES)]
                    path = incoming / f"{len(expected)+1:05}_{title}.txt"
                    temporary = path.with_suffix(".tmp")
                    temporary.write_text(title + "\n" + body, encoding="utf-8")
                    temporary.rename(path)
                    expected[str(path.resolve())] = category
                    main.atomic_write(folder / "labels.json", json.dumps(expected, ensure_ascii=False, indent=2))
                    next_file += interval
                    last_report = float("-inf")
                if time.monotonic() - last_report >= 30:
                    report("RUNNING"); last_report = time.monotonic()
                time.sleep(min(5, max(.1, next_file - time.monotonic())))
            deadline = time.monotonic() + 300
            while snapshot(folder, expected)["pending"] and time.monotonic() < deadline and process.poll() is None:
                report("SETTLING"); time.sleep(2)
            report("COMPLETED" if not snapshot(folder, expected)["pending"] else "INCOMPLETE")
        except BaseException:
            report("INTERRUPTED")
            raise
        finally:
            stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "worker", "stop"))
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--hours", type=float, default=24)
    parser.add_argument("--interval", type=float, default=300)
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.mode == "stop":
        if not (folder / "report.json").is_file() or not (folder / "state.sqlite").is_file():
            parser.error("검증 폴더를 확인하세요.")
        (folder / "STOP").touch()
    elif args.mode == "worker": worker(folder)
    else: run(folder, args.hours, args.interval)
