"""Claude Code's year: the prompt log (~/.claude/history.jsonl) and the lifetime counters in ~/.claude.json.

Transcripts are deleted after cleanupPeriodDays (30 by default), but these two files are kept, so they carry the year cards.
Only timestamps and counts come out of them. Each prompt in history.jsonl is looked at once, on this machine, for the little
counts (was there a please, a thank-you, a question mark?), and its text is dropped right there.
"""
from __future__ import annotations

import json
import os
from datetime import datetime

from ..engine.pp_common import BUILTIN_COMMANDS, parse_ts
from ..stats import marks


def config_dir() -> str:
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def counters_path() -> str | None:
    """~/.claude.json, or .claude.json inside CLAUDE_CONFIG_DIR when that is set."""
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    cands = ([os.path.join(env, ".claude.json")] if env else []) + [os.path.join(os.path.expanduser("~"), ".claude.json")]
    return next((p for p in cands if os.path.isfile(p)), None)


def read_counters() -> dict:
    p = counters_path()
    if not p:
        return {}
    try:
        with open(p, encoding="utf-8") as fh:
            j = json.load(fh)
    except (OSError, ValueError):
        return {}
    first = parse_ts(j.get("firstStartTime"))
    projects = j.get("projects") if isinstance(j.get("projects"), dict) else {}
    return {
        "first_use": datetime.fromtimestamp(first).strftime("%Y-%m-%d") if first else None,
        "launches": int(j["numStartups"]) if isinstance(j.get("numStartups"), int) else None,
        "projects": len(projects) if projects else None,
        "queued_messages": int(j["promptQueueUseCount"]) if isinstance(j.get("promptQueueUseCount"), int) else None,
    }


def _is_prompt(display: str) -> bool:
    d = (display or "").strip()
    if not d:
        return False
    if d.startswith("/"):
        return d.split()[0].split(":")[0] not in BUILTIN_COMMANDS
    return True


def read_history(start: float, end: float) -> dict | None:
    """When every prompt in [start, end) was typed, how many sessions they belong to and the days of each (`chats`), and what
    each prompt adds to the little counts ({time: marks}, without slash commands); None when there is no log."""
    p = os.path.join(config_dir(), "history.jsonl")
    if not os.path.isfile(p):
        return None
    times, chats, earliest, marked = [], {}, None, {}
    try:
        with open(p, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(r, dict):
                    continue
                t = parse_ts(r.get("timestamp"))
                if t is None:
                    continue
                earliest = t if earliest is None else min(earliest, t)
                text = str(r.get("display") or "")
                if not (start <= t < end) or not _is_prompt(text):
                    continue
                times.append(t)
                if not text.lstrip().startswith("/"):
                    marked[t] = marks(text)
                if r.get("sessionId"):
                    chats.setdefault(str(r["sessionId"]), set()).add(datetime.fromtimestamp(t).date())
    except OSError:
        return None
    return {"times": sorted(times), "sessions": len(chats), "earliest": earliest, "marks": marked, "chats": list(chats.values())}
