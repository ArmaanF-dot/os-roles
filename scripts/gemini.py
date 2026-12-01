"""Minimal Gemini REST client with Google Search grounding.

The model is one setting (GEMINI_MODEL). Free-tier grounding exists only on
gemini-2.5-flash / gemini-2.5-flash-lite (500 grounded requests a day, shared);
(1 Dec 2026: gemini-2.5-flash is closed to keys created after Google retired it, so the
default is gemini-3.8-flash; grounding there may need billing.)
on Gemini 3 models it needs billing. If Google retires the model or grounding is
refused, the call raises and the agent stops and alerts (hard rule 10).

Tests never call this module's network code: they pass a fake `post` function
that returns a recorded response from tests/fixtures/gemini/.
"""
import json
import os
import re
import time
from dataclasses import dataclass, field

import requests

DEFAULT_MODEL = "gemini-3.8-flash"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MIN_GAP_SECONDS = 7  # stays under ~10 requests a minute

_last_call = [0.0]


@dataclass
class Grounded:
    text: str
    queries: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)  # {"uri", "title"}

    def json(self):
        return extract_json(self.text)

    def mentions(self, needle: str) -> bool:
        needle = needle.lower()
        return any(needle in (s.get("title", "") + " " + s.get("uri", "")).lower() for s in self.sources)


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL


def _http_post(url: str, body: dict, key: str) -> dict:
    gap = MIN_GAP_SECONDS - (time.monotonic() - _last_call[0])
    if gap > 0:
        time.sleep(gap)
    resp = requests.post(url, json=body, headers={"x-goog-api-key": key}, timeout=120)
    _last_call[0] = time.monotonic()
    if resp.status_code != 200:
        # Never echo the key; the body is Google's error message.
        raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json()


def parse_response(raw: dict) -> Grounded:
    cands = raw.get("candidates") or []
    if not cands:
        raise RuntimeError(f"Gemini returned no candidates: {json.dumps(raw)[:300]}")
    cand = cands[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    if not text.strip():
        raise RuntimeError(f"Gemini returned empty text (finishReason={cand.get('finishReason')})")
    meta = cand.get("groundingMetadata") or {}
    sources = [
        {"uri": c["web"].get("uri", ""), "title": c["web"].get("title", "")}
        for c in meta.get("groundingChunks") or [] if "web" in c
    ]
    return Grounded(text=text, queries=list(meta.get("webSearchQueries") or []), sources=sources)


def ask(prompt: str, *, post=None, search: bool = True) -> Grounded:
    """One grounded call. Raises on any failure."""
    key = os.environ.get("GEMINI_API_KEY", "")
    if post is None and not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1},
    }
    if search:
        body["tools"] = [{"google_search": {}}]
    url = API.format(model=model_name())
    raw = (post or _http_post)(url, body, key)
    result = parse_response(raw)
    if search and not result.queries:
        raise RuntimeError("Gemini did not run any Google Search (grounding unavailable on this model or key?)")
    return result


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str):
    """Grounded calls cannot force JSON mode, so take the JSON object from the text."""
    m = _FENCE.search(text)
    candidate = m.group(1) if m else text
    start, end = candidate.find("{"), candidate.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in Gemini output")
    return json.loads(candidate[start:end + 1])
