"""Run an isolated, timed evaluation without changing the user's classification DB."""
import argparse
import contextlib
import json
import os
import time
import math
import statistics
from datetime import datetime
from pathlib import Path

import evaluation
import main
import config_policy


def run(labels_path):
    labels = json.loads(labels_path.read_text(encoding="utf-8-sig"))
    if not isinstance(labels, dict) or not labels: raise ValueError("정답표가 비어 있습니다.")
    folder = main.ROOT / "data" / "benchmarks" / ("eval_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    folder.mkdir(parents=True)
    main.DB_PATH = folder / "evaluation.db"
    main.init_db()
    config = main.load_config()
    config.update(cache_text=False, fallback_model="", skip_completed=False)
    started = time.perf_counter()
    timings, errors = [], []
    with open(os.devnull, "w", encoding="utf-8") as sink:
        for i, path in enumerate(labels, 1):
            begin = time.perf_counter()
            try:
                with contextlib.redirect_stdout(sink):
                    completed = main.scan(Path(path).parent, config, [Path(path)])
                if not completed: errors.append({"path": path, "error": "CLASSIFICATION_FAILED"})
            except Exception as exc:
                errors.append({"path": path, "error": type(exc).__name__})
            timings.append(time.perf_counter() - begin)
            if i % 25 == 0 or i == len(labels):
                print(f"{i}/{len(labels)} 경과 {time.perf_counter()-started:.1f}초", flush=True)
    elapsed = time.perf_counter() - started
    result = evaluation.report(labels, main.DB_PATH)
    ordered = sorted(timings)
    result.update(seconds=elapsed, seconds_per_file=elapsed/len(labels), model=config["ollama_model"],
                  median_file_seconds=statistics.median(timings),
                  p95_file_seconds=ordered[math.ceil(.95 * len(ordered)) - 1], errors=errors,
                  max_file_seconds=max(timings), policy_version=main.POLICY_VERSION,
                  config_fingerprint=config_policy.fingerprint(config, main.POLICY_VERSION))
    main.atomic_write(folder / "report.json", json.dumps(result, ensure_ascii=False, indent=2))
    print(f"정확도 {result['accuracy']:.1%}, 검토율 {result['review_rate']:.1%}, "
          f"검토 없이 오분류 {result['false_pass_count']}개, 총 {elapsed:.1f}초", flush=True)
    print(f"보고서 {folder / 'report.json'}", flush=True)
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", type=Path, required=True)
    run(parser.parse_args().labels)
