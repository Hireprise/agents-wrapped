"""Codex's year: when each prompt was typed, from every rollout this year. Only timestamps are kept."""
from __future__ import annotations

import json

from ..engine.pp_codex import INJECTED, open_rollout, rollout_files, user_text
from ..engine.pp_common import parse_ts


def prompt_times(roots: list[str], start: float) -> dict:
    files, unreadable = rollout_files(roots, start)
    times, sessions = [], 0
    for p in files:
        try:
            fh = open_rollout(p)
            if fh is None:
                continue
            found = script = False
            with fh:
                for line in fh:
                    # a cheap substring test first, since most rows are tool output
                    if '"session_meta"' in line:
                        try:
                            orig = str((json.loads(line).get("payload") or {}).get("originator") or "").lower()
                        except ValueError:
                            orig = ""
                        script = "exec" in orig or "sdk" in orig
                        if script:
                            break
                    if '"user_message"' not in line and '"UserMessage"' not in line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    text = user_text(r) if isinstance(r, dict) else None
                    if not text or not text.strip() or text.lstrip().startswith(INJECTED):
                        continue
                    t = parse_ts(r.get("timestamp"))
                    if t and t >= start:
                        times.append(t)
                        found = True
            sessions += found and not script
        except OSError:
            continue
    times.sort()
    return {"times": times, "sessions": sessions, "earliest": times[0] if times else None, "unreadable": unreadable}
