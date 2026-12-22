import argparse
import contextlib
import io
import json
import os
import time
import math
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path

import main


TOPICS = {
    "영수증": [
        "현금영수증. 상호 행복마트. 결제 금액 {amount}원. 카드 결제가 완료되었습니다.",
        "택시 이용 영수증입니다. 운임 {amount}원, 결제 승인 완료.",
        "식당 결제 영수증. 식사 대금 {amount}원과 부가세가 포함됩니다."],
    "계약서": [
        "근로계약서. 근로 시간과 월 임금 {amount}원에 합의하며 당사자가 서명합니다.",
        "용역 계약서. 계약 금액은 {amount}원이며 납품 및 검수 조건을 정합니다.",
        "임대차 계약서. 임대인과 임차인은 보증금 {amount}원과 계약 기간에 합의합니다."],
    "취업": [
        "채용 지원서. 지원 직무는 데이터 분석이며 프로젝트 {number} 참여 경험을 기재합니다.",
        "면접 준비 자료. 지원 회사의 채용 절차와 자기소개 질문을 정리합니다.",
        "이력서. 경력과 보유 기술을 정리하고 입사 지원 동기를 작성합니다."],
    "학습": [
        "파이썬 학습 노트. 반복문과 리스트 사용법을 공부하고 예제를 실습합니다.",
        "수학 공부 자료. 확률의 기본 개념을 학습하고 연습 문제를 풉니다.",
        "영어 학습 기록. 단어와 문법을 복습하고 다음 학습 목표를 설정합니다."],
    "업무자료": [
        "팀 업무 보고서. 프로젝트 진행 상황과 다음 주 업무 계획을 공유합니다.",
        "회의록. 고객 요청 사항과 담당자별 후속 업무 및 마감일을 정리합니다.",
        "사업 운영 자료. 분기 매출 목표 {amount}원과 업무 일정 및 위험 요인을 검토합니다."],
    "기타 문서": [
        "가족 여행 메모. 주말 방문할 장소와 준비물을 정리합니다.",
        "개인 취미 기록. 화분 관리 방법과 주간 관찰 내용을 적습니다.",
        "일상 메모. 도서관 운영 시간과 산책 경로를 기록합니다."],
}


def generate(folder, count, categories):
    import openpyxl
    import pymupdf
    from docx import Document
    folder.mkdir(parents=True, exist_ok=True)
    prefix = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    extensions = [".txt", ".md", ".pdf", ".docx", ".xlsx"]
    samples = []
    for i in range(count):
        category = categories[i % len(categories)]
        templates = TOPICS[category]
        body = templates[(i // len(categories)) % len(templates)].format(
            amount=10000 + i * 137, number=i + 1)
        body += f"\n문서 번호 {i+1:04d}. 작성일 2026-{i%12+1:02d}-{i%28+1:02d}."
        extension = extensions[(i // len(categories)) % len(extensions)]
        path = folder / f"LFS_{prefix}_{i+1:03d}{extension}"
        with path.open("xb") as output:
            if extension in {".txt", ".md"}:
                output.write(body.encode("utf-8"))
            elif extension == ".docx":
                doc = Document()
                for line in body.splitlines(): doc.add_paragraph(line)
                doc.save(output)
            elif extension == ".xlsx":
                book = openpyxl.Workbook()
                for line in body.splitlines(): book.active.append([line])
                book.save(output)
                book.close()
            else:
                with pymupdf.open() as pdf:
                    page = pdf.new_page()
                    page.insert_textbox(pymupdf.Rect(40, 40, 550, 750), body,
                                        fontname="korea", fontsize=13)
                    output.write(pdf.tobytes())
        samples.append((path.resolve(), category))
    return samples


def main_benchmark():
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--count", type=int, default=300)
    args = parser.parse_args()
    config = main.load_config()
    categories = config["categories"]
    if args.count < 1 or not categories or any(c not in TOPICS for c in categories):
        parser.error("문서 수 또는 카테고리 설정을 확인하세요.")
    config.update(cache_text=False, fallback_model="", skip_completed=True)
    run = main.ROOT / "data" / "benchmarks" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    run.mkdir(parents=True)
    start = time.perf_counter()
    samples = generate(args.folder, args.count, categories)
    generation = time.perf_counter() - start
    (run / "labels.json").write_text(json.dumps({str(p): c for p, c in samples}, ensure_ascii=False, indent=2), encoding="utf-8")
    main.DB_PATH = run / "benchmark.db"
    main.init_db()
    print(f"문서 {len(samples)}개 생성 완료. 생성 {generation:.1f}초. 분류 시작.", flush=True)
    started = time.perf_counter()
    errors = 0
    timings = []
    with open(os.devnull, "w", encoding="utf-8") as sink:
        for i, (path, expected) in enumerate(samples, 1):
            file_started = time.perf_counter()
            try:
                with contextlib.redirect_stdout(sink):
                    done = main.scan(path.parent, config, [path])
                if not done: errors += 1
            except Exception:
                errors += 1
            timings.append(time.perf_counter() - file_started)
            if i % 10 == 0 or i == len(samples):
                elapsed = time.perf_counter() - started
                print(f"{i}/{len(samples)} 완료, 실패 {errors}, 경과 {elapsed:.1f}초", flush=True)
    elapsed = time.perf_counter() - started
    results = []
    with main.connect() as db:
        for path, expected in samples:
            row = db.execute("SELECT category,status,confidence FROM classifications WHERE source_path=? ORDER BY id DESC LIMIT 1", (str(path),)).fetchone()
            results.append({"file": path.name, "expected": expected, "actual": row["category"] if row else None,
                            "status": row["status"] if row else "MISSING",
                            "confidence": row["confidence"] if row else None})
    correct = sum(r["actual"] == r["expected"] for r in results)
    ordered = sorted(timings)
    false_pass = sum(r["status"] == "CLASSIFIED" and r["actual"] != r["expected"] for r in results)
    report = {"count": len(samples), "generation_seconds": generation, "classification_seconds": elapsed,
              "seconds_per_file": elapsed / len(samples), "correct": correct,
              "accuracy": correct / len(samples), "statuses": dict(Counter(r["status"] for r in results)),
              "false_pass_count": false_pass, "median_file_seconds": statistics.median(timings),
              "p95_file_seconds": ordered[math.ceil(.95 * len(ordered)) - 1],
              "model": config["ollama_model"], "results": results}
    (run / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"측정 완료: 분류 {elapsed:.1f}초, 정확도 {correct}/{len(samples)}, 상태 {report['statuses']}", flush=True)
    print(f"보고서 {run / 'report.json'}", flush=True)


if __name__ == "__main__":
    main_benchmark()
