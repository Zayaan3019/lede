"""A small, defensive LLM client.

* Provider chain: each configured Gemini model in turn (separate quotas), then
  Groq if a key is set. A 429 or 5xx moves on to the next model; the model is
  then benched for a cool-down so later calls in the same cycle skip it.
* A process-wide rate limiter keeps calls under ``LLM_RPM``.
* Every call, failed or not, is written to ``llm_calls`` so the admin
  dashboard can show latency, failure rate and which model is serving.
* JSON is requested natively and validated by the caller; a malformed
  response is treated like a failed call.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass

import httpx

from .. import db
from ..config import settings

log = logging.getLogger(__name__)


class LLMUnavailable(RuntimeError):
    pass


@dataclass
class LLMResult:
    data: dict
    provider: str
    model: str


class _RateLimiter:
    def __init__(self, rpm: int):
        self.interval = 60.0 / max(rpm, 1)
        self.next_at = 0.0
        self.lock = threading.Lock()

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            delay = self.next_at - now
            self.next_at = max(now, self.next_at) + self.interval
        if delay > 0:
            time.sleep(delay)


_limiter = _RateLimiter(settings.llm_rpm)
_benched: dict[str, float] = {}  # model -> monotonic time it may be used again
_client = httpx.Client(timeout=60)


def _record(purpose: str, provider: str, model: str, ok: bool, latency_ms: int,
            in_tok: int | None, out_tok: int | None, error: str | None) -> None:
    try:
        db.execute(
            "INSERT INTO llm_calls (purpose, provider, model, ok, latency_ms, in_tokens, out_tokens, error)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (purpose, provider, model, ok, latency_ms, in_tok, out_tok, (error or "")[:300] or None))
    except Exception:  # observability must never break the pipeline
        log.exception("could not record llm call")


def _parse_json(text: str) -> dict:
    """Parse a model's JSON, tolerating code fences, a bare top-level list, or
    several objects separated by commas (seen from small models)."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < 0:
            raise ValueError("no JSON object in response")
        chunk = text[start:end + 1]
        try:
            data = json.loads(chunk)
        except json.JSONDecodeError:
            data = json.loads("[" + chunk + "]")
    if isinstance(data, list):
        return {"items": data}
    if not isinstance(data, dict):
        raise ValueError("JSON is not an object")
    return data


def _gemini(model: str, system: str, prompt: str, schema: dict | None = None) -> tuple[dict, int | None, int | None]:
    r = _client.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        params={"key": settings.gemini_api_key},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                                 "maxOutputTokens": 4096,
                                 **({"responseJsonSchema": schema} if schema else {})},
        })
    if r.status_code != 200:
        raise httpx.HTTPStatusError(f"HTTP {r.status_code}: {r.text[:200]}", request=r.request, response=r)
    body = r.json()
    cands = body.get("candidates") or []
    if not cands:
        raise ValueError(f"no candidates (blocked?): {str(body.get('promptFeedback'))[:150]}")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    usage = body.get("usageMetadata") or {}
    return _parse_json(text), usage.get("promptTokenCount"), usage.get("candidatesTokenCount")


def _groq(system: str, prompt: str) -> tuple[dict, int | None, int | None]:
    r = _client.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        json={"model": settings.groq_model, "temperature": 0.2, "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
    if r.status_code != 200:
        raise httpx.HTTPStatusError(f"HTTP {r.status_code}: {r.text[:200]}", request=r.request, response=r)
    body = r.json()
    usage = body.get("usage") or {}
    return (_parse_json(body["choices"][0]["message"]["content"]),
            usage.get("prompt_tokens"), usage.get("completion_tokens"))


def available() -> bool:
    return bool(settings.gemini_api_key or settings.groq_api_key)


def complete_json(system: str, prompt: str, purpose: str, schema: dict | None = None) -> LLMResult:
    chain: list[tuple[str, str]] = []
    if settings.gemini_api_key:
        chain += [("gemini", m) for m in settings.gemini_models]
    if settings.groq_api_key:
        chain.append(("groq", settings.groq_model))
    if not chain:
        raise LLMUnavailable("no LLM key configured")
    errors = []
    for provider, model in chain:
        if _benched.get(model, 0) > time.monotonic():
            continue
        for attempt in (1, 2):
            _limiter.wait()
            t0 = time.perf_counter()
            try:
                data, tin, tout = (_gemini(model, system, prompt, schema) if provider == "gemini"
                                  else _groq(system, prompt))
                _record(purpose, provider, model, True, int((time.perf_counter() - t0) * 1000), tin, tout, None)
                return LLMResult(data, provider, model)
            except Exception as exc:
                latency = int((time.perf_counter() - t0) * 1000)
                msg = f"{type(exc).__name__}: {exc}"
                _record(purpose, provider, model, False, latency, None, None, msg)
                errors.append(f"{model}: {msg[:120]}")
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status == 503 and attempt == 1:
                    time.sleep(2)  # "high demand" spikes are short; one retry often lands
                    continue
                if status == 429:
                    _benched[model] = time.monotonic() + 120  # quota: rest this model for 2 minutes
                elif status and status >= 500:
                    _benched[model] = time.monotonic() + 20
                break
    raise LLMUnavailable("; ".join(errors) or "all models benched")
