"""Client for a local language model served by Ollama (https://ollama.com).

The model never decides anything: thresholds, verdicts and scores come from app/forecast.py and app/hiking.py.
The model only writes sentences about numbers it is given, and its output is checked (app/assistant.py) before
it is shown. If Ollama is down, or the model is not pulled yet, every call returns None and the caller uses
the deterministic text instead.

Model choice: qwen2.5:1.5b (about 1 GB) writes reasonable Russian on a CPU. qwen2.5:0.5b (about 400 MB) is the
fallback for weak machines; quality is lower.
"""
import logging
import time

import httpx

from app.config import settings

log = logging.getLogger("smogroute.ai")
_status_cache: dict = {"at": 0.0, "status": None}
STATUS_TTL = 30.0


def _url(path: str) -> str:
    return settings.ollama_url.rstrip("/") + path


def status() -> dict:
    """Is Ollama reachable, and is the configured model pulled? Cached for 30 seconds."""
    now = time.time()
    if _status_cache["status"] is not None and now - _status_cache["at"] < STATUS_TTL:
        return _status_cache["status"]
    st = {"available": False, "model": settings.ollama_model, "model_present": False, "reason": ""}
    try:
        r = httpx.get(_url("/api/tags"), timeout=3)
        r.raise_for_status()
        names = {m.get("name", "") for m in r.json().get("models", [])}
        st["available"] = True
        st["model_present"] = settings.ollama_model in names or f"{settings.ollama_model}:latest" in names
        if not st["model_present"]:
            st["reason"] = f"model {settings.ollama_model} is not pulled yet"
    except Exception as e:
        st["reason"] = f"Ollama unreachable ({type(e).__name__})"
    _status_cache.update(at=now, status=st)
    return st


def chat(system: str, user: str, *, json_mode: bool = False, max_tokens: int = 220, timeout: float = 60) -> str | None:
    """One non-streaming chat turn. Returns the model's text, or None on any problem."""
    st = status()
    if not st["model_present"]:
        return None
    body = {
        "model": settings.ollama_model,
        "stream": False,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "options": {"temperature": 0.2, "num_predict": max_tokens},
    }
    if json_mode:
        body["format"] = "json"
    try:
        r = httpx.post(_url("/api/chat"), json=body, timeout=timeout)
        r.raise_for_status()
        text = ((r.json().get("message") or {}).get("content") or "").strip()
        return text or None
    except Exception as e:  # a model that is slow or crashed must never break a page
        log.warning("ollama chat failed: %s", e)
        _status_cache.update(at=0.0, status=None)
        return None
