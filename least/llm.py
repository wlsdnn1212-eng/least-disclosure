# -*- coding: utf-8 -*-
"""Minimal Nebius Token Factory client (OpenAI-compatible chat completions), stdlib only.

The project calls the Token Factory inference API directly -- not through a router or
another provider -- at ``https://api.tokenfactory.nebius.com/v1``.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

BASE_URL = "https://api.tokenfactory.nebius.com/v1"
DEFAULT_MODEL = os.environ.get("NEBIUS_MODEL", "deepseek-ai/DeepSeek-V4-Pro")


class NebiusError(RuntimeError):
    def __init__(self, message: str, status: Optional[int] = None, body: Optional[str] = None):
        super().__init__(message)
        self.status = status
        self.body = body


def api_key_from_env() -> Optional[str]:
    key = os.environ.get("NEBIUS_API_KEY", "").strip()
    return key or None


def _request(url: str, api_key: str, payload: Optional[dict] = None, timeout: int = 90) -> Dict[str, Any]:
    data = None
    headers = {"Authorization": "Bearer " + api_key, "Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        raise NebiusError("HTTP %s from %s: %s" % (e.code, url, body[:300]), status=e.code, body=body)
    except urllib.error.URLError as e:
        raise NebiusError("network error for %s: %s" % (url, e))


def list_models(api_key: Optional[str] = None, base: str = BASE_URL, timeout: int = 30) -> List[str]:
    api_key = api_key or api_key_from_env()
    if not api_key:
        raise NebiusError("NEBIUS_API_KEY is not set")
    data = _request(base.rstrip("/") + "/models", api_key, None, timeout)
    return [m.get("id") for m in data.get("data", []) if m.get("id")]


def chat(
    messages: List[Dict[str, str]],
    *,
    api_key: Optional[str] = None,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.0,
    max_tokens: int = 700,
    base: str = BASE_URL,
    timeout: int = 90,
) -> Dict[str, Any]:
    """One chat completion.  Returns content, usage, request id and measured latency."""
    api_key = api_key or api_key_from_env()
    if not api_key:
        raise NebiusError("NEBIUS_API_KEY is not set")
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    t0 = time.perf_counter()
    data = _request(base.rstrip("/") + "/chat/completions", api_key, payload, timeout)
    latency_ms = (time.perf_counter() - t0) * 1000.0
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise NebiusError("unexpected response shape: %s" % json.dumps(data)[:300])
    return {
        "content": content or "",
        "usage": data.get("usage", {}),
        "request_id": data.get("id"),
        "model": data.get("model", model),
        "latency_ms": latency_ms,
        "raw": data,
    }
