"""Codex's year: when each prompt was typed, from every rollout this year. Only timestamps are kept."""
from __future__ import annotations

import json

from ..engine.pp_codex import INJECTED, rollout_files, rollout_lines, user_text
from ..engine.pp_common import MALFORMED, parse_ts


def _originator(line: str) -> str:
    return str((json.loads(line).get("payload") or {}).get("originator") or "").lower()


def _typed_at(line: str) -> float | None:
    """When the prompt in this row was typed; None for a row that isn't one."""
    r = json.loads(line)
    text = user_text(r)
    if not text or not text.strip() or text.lstrip().startswith(INJECTED):
        return None
    return parse_ts(r.get("timestamp"))


def prompt_times(roots: list[str], start: float) -> dict:
    files, unreadable = rollout_files(roots, start)
    times, sessions, damaged = [], 0, []
    for p in files:
        found = script = False
        for line in rollout_lines(p, damaged):
            try:
                # a cheap substring test first, since most rows are tool output
                if '"session_meta"' in line:
                    orig = _originator(line)
                    script = "exec" in orig or "sdk" in orig
                    if script:
                        break
                t = _typed_at(line) if '"user_message"' in line or '"UserMessage"' in line else None
            except MALFORMED:
                continue  # not JSON, or not the shape of a row
            if t and t >= start:
                times.append(t)
                found = True
        sessions += found and not script
    times.sort()
    return {"times": times, "sessions": sessions, "earliest": times[0] if times else None, "unreadable": unreadable, "damaged": len(damaged)}
