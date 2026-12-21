"""Only communicate with an explicitly allowed local Ollama model."""
import json
from urllib.parse import urlparse
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Ollama 주소의 리디렉션은 허용하지 않습니다.")


def endpoint(config):
    value = config["ollama_endpoint"].rstrip("/")
    parsed = urlparse(value)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "::1"}
            or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Ollama 주소는 HTTP 루프백 주소여야 합니다.")
    return value


def request(config, path, payload=None):
    if path not in {"/api/show", "/api/tags", "/api/generate"}:
        raise ValueError("허용되지 않은 Ollama API입니다.")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(endpoint(config) + path, data=data,
                                 headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req, timeout=float(config.get("request_timeout_seconds", 300))) as response:
        return json.load(response)


def validate_model(config, model):
    if not isinstance(model, str) or model not in config.get("allowed_local_models", ["qwen3:4b"]):
        raise ValueError("허용된 로컬 모델 목록에 없는 모델입니다.")
    if "cloud" in model.lower() or "remote" in model.lower():
        raise ValueError("클라우드 모델은 허용하지 않습니다.")
    info = request(config, "/api/show", {"model": model})
    if any(info.get(key) for key in ("remote_model", "remote_host", "remote")):
        raise ValueError("원격 모델은 허용하지 않습니다.")
    if not info.get("details") or not info.get("model_info"):
        raise ValueError("로컬 모델 정보를 확인할 수 없습니다.")
    return model
