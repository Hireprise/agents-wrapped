"""Keeping a full history from now on: two opt-in changes to ~/.claude/settings.json, and the ledger the hook writes.

Neither change is made without an explicit yes; each one backs up settings.json first.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from collections import Counter
from datetime import datetime

from .engine import pp_claude
from .readers.claude_year import config_dir
from .stats import is_edit, prompts_of
from .store import home

KEEP_DAYS = 36500
HOOK_MARK = "agent-wrapped"


def settings_path() -> str:
    return os.path.join(config_dir(), "settings.json")


def _read_settings() -> dict:
    p = settings_path()
    if not os.path.isfile(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("settings.json is not a JSON object")
    return data


def _write_settings(data: dict) -> str:
    p = settings_path()
    backup = None
    if os.path.isfile(p):
        backup = p + f".bak-agent-wrapped-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        shutil.copy2(p, backup)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, p)
    return backup or ""


def hook_command() -> str:
    """How the SessionEnd hook calls back: this Python and this script."""
    here = os.path.abspath(__file__)
    script = os.path.join(os.path.dirname(os.path.dirname(here)), "wrapped.py")
    return f'"{sys.executable}" "{script}" ledger-append'


def _has_hook(data: dict) -> bool:
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return False

    groups = hooks.get("SessionEnd")
    if not isinstance(groups, list):
        return False

    for group in groups:
        if not isinstance(group, dict):
            continue
        entries = group.get("hooks")
        if not isinstance(entries, list):
            continue
        for hook in entries:
            if (isinstance(hook, dict)
                    and HOOK_MARK in str(hook.get("command") or "")
                    and "ledger-append" in str(hook.get("command") or "")):
                return True
    return False


def status() -> dict:
    try:
        data = _read_settings()
        readable = True
    except (OSError, ValueError):
        data, readable = {}, False
    days = data.get("cleanupPeriodDays")
    ledger = os.path.join(home(), "ledger.jsonl")
    return {"settings": settings_path(), "readable": readable, "cleanup_period_days": days,
            "transcripts_kept_days": days if isinstance(days, int) and days > 0 else 30,
            "keeps_full_history": isinstance(days, int) and days >= 365, "ledger_hook": _has_hook(data),
            "ledger": ledger, "ledger_sessions": _count_lines(ledger)}


def _count_lines(p: str) -> int:
    try:
        with open(p, encoding="utf-8") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def keep_transcripts() -> dict:
    data = _read_settings()
    before = data.get("cleanupPeriodDays")
    data["cleanupPeriodDays"] = KEEP_DAYS
    backup = _write_settings(data)
    return {"changed": "cleanupPeriodDays", "before": before, "after": KEEP_DAYS, "backup": backup}


def add_ledger_hook() -> dict:
    data = _read_settings()
    if _has_hook(data):
        return {"changed": None, "note": "The SessionEnd hook is already there."}
    hooks = data.setdefault("hooks", {})
    hooks.setdefault("SessionEnd", []).append({"hooks": [{"type": "command", "command": hook_command(), "timeout": 30}]})
    backup = _write_settings(data)
    return {"changed": "hooks.SessionEnd", "command": hook_command(), "backup": backup}


def ledger_append(stdin_text: str) -> int:
    """Called by the SessionEnd hook: append this session's counts, never its text. Always exits 0 so it can't block."""
    try:
        info = json.loads(stdin_text or "{}")
        path = info.get("transcript_path")
        if not path or not os.path.isfile(path):
            return 0
        s = pp_claude.read_session(path)
        if not s or s.get("script"):
            return 0
        prompts = prompts_of(s)
        if not prompts:
            return 0
        hours = Counter(datetime.fromtimestamp(ev["t"]).hour for ev in prompts if ev.get("t"))
        edits = [ev for ev in s["events"] if is_edit(ev)]
        row = {"v": 1, "logged": int(time.time()), "agent": "claude-code", "session": str(info.get("session_id") or s["id"]),
               "start": s.get("start"), "end": s.get("end"), "prompts": len(prompts),
               "hours": [hours.get(h, 0) for h in range(24)], "models": (s.get("replies") or {}).get("models") or {},
               "tokens": (s.get("replies") or {}).get("tokens") or {}, "lines_added": sum(ev.get("add", 0) for ev in edits),
               "edits": len(edits), "subagents": sum(1 for ev in s["events"] if ev.get("parallel"))}
        with open(os.path.join(home(), "ledger.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    except Exception:  # noqa: BLE001 - a hook must never fail the session it ends
        return 0
    return 0
