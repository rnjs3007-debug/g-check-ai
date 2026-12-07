"""Process-local Ollama warmup state; no database access or check decisions."""

from __future__ import annotations

import http.client
import os
from threading import Lock, Thread

from . import local_ai, retrieval


EMBEDDING_MODEL = retrieval.MODEL
WARMUP_TIMEOUT_SECONDS = 120
_lock = Lock()
_state: str | None = None
_failure_reason: str | None = None
_generation = 0


def explanation_model() -> str:
    return os.getenv("G_CHECK_EXPLANATION_MODEL", local_ai.MODEL).strip() or local_ai.MODEL


def phase() -> str | None:
    if os.getenv("G_CHECK_LOCAL_AI") != "1":
        return "disabled"
    with _lock:
        return _state


def failure_reason() -> str | None:
    with _lock:
        return _failure_reason


def _finish(generation: int, state: str, reason: str | None = None) -> None:
    global _state, _failure_reason
    with _lock:
        if generation == _generation:
            _state, _failure_reason = state, reason


def _warm(generation: int) -> None:
    if not retrieval._model_location_is_allowed():
        _finish(generation, "unavailable", "unavailable")
        return
    model = explanation_model()
    try:
        tags = local_ai._request("/api/tags", timeout=3)
        available = {item.get("name", "").removesuffix(":latest")
                     for item in tags.get("models", []) if isinstance(item, dict)
                     and not item.get("remote_model")}
        if model.removesuffix(":latest") not in available or EMBEDDING_MODEL not in available:
            _finish(generation, "unavailable", "model_missing")
            return
        chat = local_ai._request("/api/chat", {
            "model": model, "stream": False, "think": False,
            "keep_alive": local_ai.KEEP_ALIVE,
            "options": {"temperature": 0, "num_predict": 16},
            "messages": [{"role": "user", "content": "안녕하세요. 한 문장으로 답하세요."}],
        }, timeout=WARMUP_TIMEOUT_SECONDS)
        if not isinstance(chat.get("message", {}).get("content"), str):
            raise ValueError("Explanation warmup response has no text")
        embedded = local_ai._request("/api/embed", {
            "model": EMBEDDING_MODEL, "input": ["공고 근거"],
            "keep_alive": local_ai.KEEP_ALIVE,
        }, timeout=WARMUP_TIMEOUT_SECONDS)
        if not embedded.get("embeddings"):
            raise ValueError("Embedding warmup response has no vector")
    except TimeoutError:
        _finish(generation, "unavailable", "timeout")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, http.client.HTTPException):
        _finish(generation, "unavailable", "unavailable")
    else:
        _finish(generation, "ready")


def start_warmup() -> Thread | None:
    """Start after server startup without delaying health or other routes."""
    global _state, _failure_reason, _generation
    with _lock:
        _generation += 1
        generation = _generation
        _state = "warming" if os.getenv("G_CHECK_LOCAL_AI") == "1" else "disabled"
        _failure_reason = None
    if _state == "disabled":
        return None
    worker = Thread(target=_warm, args=(generation,), name="g-check-ai-warmup", daemon=True)
    worker.start()
    return worker


def status() -> dict:
    model = explanation_model()
    result = {"enabled": os.getenv("G_CHECK_LOCAL_AI") == "1", "model": model,
              "endpoint": "http://127.0.0.1:11434", "embedding_model": EMBEDDING_MODEL,
              "loaded": None}
    if not result["enabled"]:
        return {**result, "state": "disabled"}
    current = phase()
    if current is None:
        current = "ready" if local_ai.status()["state"] == "ready" else "unavailable"
    try:
        tags = local_ai._request("/api/tags", timeout=2)
        available = {item.get("name", "").removesuffix(":latest")
                     for item in tags.get("models", []) if isinstance(item, dict)
                     and not item.get("remote_model")}
        if model.removesuffix(":latest") not in available or EMBEDDING_MODEL not in available:
            current = "unavailable"
        active = local_ai._request("/api/ps", timeout=2)
        loaded = {item.get("name", "").removesuffix(":latest")
                  for item in active.get("models", []) if isinstance(item, dict)}
        result["loaded"] = model.removesuffix(":latest") in loaded and EMBEDDING_MODEL in loaded
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, http.client.HTTPException):
        current = "unavailable" if current != "warming" else current
    return {**result, "state": current}
