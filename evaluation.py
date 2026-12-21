"""Read-only evaluation against human labels."""
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path


def report(labels, database):
    if not isinstance(labels, dict) or not labels or not all(isinstance(v, str) and v for v in labels.values()):
        raise ValueError("정답은 파일 경로와 카테고리로 구성된 JSON 객체여야 합니다.")
    database = Path(database).resolve()
    if not database.is_file(): raise FileNotFoundError("평가 DB가 없습니다.")
    rows = []
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        for path, expected in labels.items():
            source = Path(path).resolve()
            row = db.execute("SELECT category,status FROM classifications WHERE source_path IN (?,?) ORDER BY id DESC LIMIT 1",
                             (path, str(source))).fetchone()
            status = row["status"] if row else "MISSING"
            actual = row["category"] if row and status in {"CLASSIFIED", "REVIEW_REQUIRED", "CONFIRMED"} else None
            rows.append((expected, actual, status, source.suffix.lower()))
    total = len(rows)
    correct = sum(e == a for e, a, _, _ in rows)
    reviewed = sum(s == "REVIEW_REQUIRED" for _, _, s, _ in rows)
    passed = [(e, a) for e, a, s, _ in rows if s == "CLASSIFIED"]
    false_pass = sum(e != a for e, a in passed)
    categories = sorted({e for e, _, _, _ in rows} | {a for _, a, _, _ in rows if a})
    per_category = {}
    for category in categories:
        tp = sum(e == category and a == category for e, a, _, _ in rows)
        fp = sum(e != category and a == category for e, a, _, _ in rows)
        fn = sum(e == category and a != category for e, a, _, _ in rows)
        precision = tp / (tp + fp) if tp + fp else 0
        recall = tp / (tp + fn) if tp + fn else 0
        per_category[category] = {"support": tp + fn, "precision": precision, "recall": recall,
                                  "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0}
    by_format = {}
    for ext in sorted({ext for _, _, _, ext in rows}):
        subset = [(e, a) for e, a, _, suffix in rows if suffix == ext]
        by_format[ext] = {"count": len(subset), "accuracy": sum(e == a for e, a in subset) / len(subset)}
    confusion = Counter((e, a or "미분류") for e, a, _, _ in rows if e != a)
    return {"total": total, "correct": correct, "accuracy": correct / total,
            "review_rate": reviewed / total, "false_pass_count": false_pass,
            "false_pass_rate": false_pass / total, "passed_count": len(passed),
            "false_pass_among_passed": false_pass / len(passed) if passed else None,
            "statuses": dict(Counter(s for _, _, s, _ in rows)), "categories": per_category,
            "macro_f1": sum(v["f1"] for v in per_category.values()) / len(per_category),
            "formats": by_format, "confusion": [{"expected": e, "actual": a, "count": n}
                                                 for (e, a), n in confusion.most_common()]}


def evaluate(labels_path, database, output=None):
    result = report(json.loads(Path(labels_path).read_text(encoding="utf-8-sig")), database)
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if output:
        from main import atomic_write
        atomic_write(output, rendered)
    print(rendered)
    return result
