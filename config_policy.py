"""Validate business settings and fingerprint the inputs that affect classification."""
import hashlib
import json
import re

import document_policy

RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10))}


def validate_categories(categories, rules, review):
    if not isinstance(categories, list) or not 1 <= len(categories) <= 50:
        raise ValueError("카테고리는 1~50개여야 합니다.")
    seen = set()
    for name in categories:
        if (not isinstance(name, str) or not name.strip() or name != name.strip()
                or len(name) > 60 or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
                or name.endswith(".") or name.split(".")[0].upper() in RESERVED):
            raise ValueError("파일 폴더명으로 사용할 수 없는 카테고리입니다.")
        if name.casefold() in seen: raise ValueError("중복 카테고리가 있습니다.")
        seen.add(name.casefold())
        if not isinstance(rules.get(name), str) or not rules[name].strip() or len(rules[name]) > 1000:
            raise ValueError(f"카테고리 기준을 입력하세요: {name}")
    if not set(review).issubset(categories): raise ValueError("검토 카테고리가 목록에 없습니다.")


def fingerprint(config, version):
    keys = ("categories", "category_rules", "review_categories", "review_threshold", "fallback_threshold",
            "ollama_endpoint", "ollama_model", "fallback_model", "allowed_local_models",
            "chunk_chars", "max_chunks", "ocr_enabled", "ocr_max_pages", "ocr_languages",
            "cache_text", "skip_duplicates", "skip_completed", "input_extensions", "request_timeout_seconds")
    payload = {key: config.get(key) for key in keys}
    payload["effective_rules"] = effective_rules(config)
    payload["policy_version"] = version
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def effective_rules(config):
    return {**document_policy.RULES, **config.get("category_rules", {})}
