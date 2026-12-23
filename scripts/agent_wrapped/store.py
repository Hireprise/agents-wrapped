"""~/.agent-wrapped/: the last payload, the local report, label batches, the ledger and the claim key."""
from __future__ import annotations

import json
import os
import sys

DEFAULT_API = "https://agent-wrapped-api.vercel.app/api/v1"


def home() -> str:
    d = os.environ.get("AGENT_WRAPPED_HOME") or os.path.join(os.path.expanduser("~"), ".agent-wrapped")
    os.makedirs(d, exist_ok=True)
    return d


def out_dir() -> str:
    d = os.path.join(home(), "out")
    os.makedirs(d, exist_ok=True)
    return d


def api_base() -> str:
    return (os.environ.get("AGENT_WRAPPED_API") or DEFAULT_API).rstrip("/")


def _claim_path() -> str:
    return os.path.join(home(), "claim.json")


def load_claim(api: str | None = None) -> dict | None:
    """The slug and claim key for this API, so a re-run updates the same page."""
    try:
        with open(_claim_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    got = data.get(api or api_base()) if isinstance(data, dict) else None
    return got if isinstance(got, dict) and got.get("slug") and got.get("claim_key") else None


def save_claim(entry: dict | None, api: str | None = None) -> None:
    p = _claim_path()
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    if entry is None:
        data.pop(api or api_base(), None)
    else:
        data[api or api_base()] = entry
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, p)
    if sys.platform != "win32":
        os.chmod(p, 0o600)
