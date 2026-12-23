"""The only network calls the skill makes, all to the Agent Wrapped API."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import __version__
from .store import api_base


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.retry_after = status, code, message, retry_after


def _call(method: str, path: str, body: dict | None = None, key: str | None = None) -> dict | None:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(api_base() + path, data=data, method=method)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", f"agent-wrapped/{__version__}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("X-Claim-Key", key)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read() or b"{}").get("error") or {}
        except ValueError:
            err = {}
        raise ApiError(e.code, err.get("code") or "http_error", err.get("message") or str(e), e.headers.get("Retry-After")) from None
    except urllib.error.URLError as e:
        raise ApiError(0, "network", f"Could not reach {api_base()}: {e.reason}") from None


def create(payload: dict) -> dict:
    return _call("POST", "/wrapped", payload)


def update(slug: str, key: str, payload: dict) -> dict:
    return _call("PUT", f"/wrapped/{slug}", payload, key)


def delete(slug: str, key: str) -> None:
    _call("DELETE", f"/wrapped/{slug}", key=key)
