"""Client for the language model (any OpenAI-compatible chat API; default Groq free tier).

The model never decides anything: thresholds, verdicts and scores come from app/forecast.py and app/hiking.py.
The model only writes sentences about numbers it is given, and its output is checked (app/assistant.py) before
it is shown. If the provider is off, has no key, times out or returns an error, every call returns None and the
caller uses the deterministic text instead.
"""
import logging
import time

import httpx

from app.config import settings

log = logging.getLogger("smogroute.ai")
_status_cache: dict = {"at": 0.0, "status": None}
last_error: str | None = None   # last provider error, shown in /ai/status for diagnosis
STATUS_TTL = 30.0


def enabled() -> bool:
    return settings.llm_provider != "none" and bool(settings.llm_api_key)


def model_name() -> str:
    return settings.llm_model


def status() -> dict:
    """Is the language model configured? Cheap (no network call), cached for 30 seconds."""
    now = time.time()
    if _status_cache["status"] is not None and now - _status_cache["at"] < STATUS_TTL:
        return _status_cache["status"]
    if settings.llm_provider == "none":
        reason = "LLM_PROVIDER=none"
    elif not settings.llm_api_key:
        reason = "LLM_API_KEY is not set"
    else:
        reason = ""
    st = {"available": enabled(), "model": settings.llm_model, "model_present": enabled(),
          "provider": settings.llm_provider, "reason": reason}
    _status_cache.update(at=now, status=st)
    return st


def chat(system: str, user: str, *, json_mode: bool = False, max_tokens: int = 220,
         timeout: float | None = None) -> str | None:
    """One non-streaming chat turn. Returns the model's text, or None on any problem."""
    global last_error
    if not enabled():
        return None
    body = {
        "model": settings.llm_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if "gpt-oss" in settings.llm_model:
        # Reasoning model: keep its thinking short, or the whole token budget goes to reasoning and the text is empty.
        body["reasoning_effort"] = "low"
        body["max_tokens"] = max(max_tokens, 600)
    try:
        r = httpx.post(
            settings.llm_base_url.rstrip("/") + "/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {settings.llm_api_key}", "User-Agent": "smogroute/1.0"},
            timeout=timeout or settings.llm_timeout,
        )
        r.raise_for_status()
        text = ((r.json()["choices"][0]["message"].get("content")) or "").strip()
        last_error = None
        return text or None
    except Exception as e:  # a slow or failing provider must never break a page
        last_error = f"{type(e).__name__}: {str(e)[:200]}"
        log.warning("llm chat failed: %s", e)
        return None
