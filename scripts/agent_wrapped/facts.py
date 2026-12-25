"""Fun facts about one person, counted by rules from their logs. They stay on this machine: no upload carries them.
The page can say the quiet hours too, which it works out from the prompts of each hour in the upload.

Each is a number and a fixed sentence, never the words of a prompt, a file name or a project name.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime

from .allowlists import own_text
from .engine.pp_common import PARALLEL_TOOLS
from .stats import THANKS_RX, local_day, prompts_of

BETTER_RX = re.compile(r"\bbetter\b", re.I)
MIN_YEAR_PROMPTS = 200


def _day(d) -> str:
    return f"{d.day} {d.strftime('%B')}"


def _longest_run(sessions: list[dict]) -> int:
    """Most agent steps in a row with no message, command or interruption from the person."""
    best = 0
    for s in sessions:
        run = 0
        for ev in s["events"]:
            if ev.get("k") == "tool" and not ev.get("sub"):
                run += 1
                best = max(best, run)
            elif ev.get("k") in ("human", "human_cmd", "interrupt", "clear"):
                run = 0
    return best


def _quiet_hours(times: list[float]) -> tuple[int, int] | None:
    """(first hour, length) of the longest stretch of the day with no prompt at all."""
    busy = {datetime.fromtimestamp(t).hour for t in times}
    best = (0, 0)
    for h in range(24):
        n = 0
        while n < 24 and (h + n) % 24 not in busy:
            n += 1
        if n > best[1]:
            best = (h, n)
    return best if best[1] else None


def _clock(h: int) -> str:
    return f"{h % 12 or 12} {'AM' if h % 24 < 12 else 'PM'}"


def find(sessions: list[dict], year_times: list[float]) -> list[dict]:
    """[{id, number, text, window}], only the ones big enough to be worth a card."""
    out = []

    def add(key, number, text, window="last 30 days"):
        out.append({"id": key, "number": number, "text": text, "window": window})

    run = _longest_run(sessions)
    if run >= 50:
        add("longest_run", run, f"{run} agent steps in a row without a word from you")
    helpers = Counter(local_day(ev["t"]) for s in sessions for ev in s["events"]
                      if ev.get("k") == "tool" and ev.get("name") in PARALLEL_TOOLS and ev.get("t") and not ev.get("rejected") and not ev.get("err"))
    if helpers:
        day, n = max(helpers.items(), key=lambda kv: (kv[1], kv[0]))
        if n >= 5:
            add("helpers_in_a_day", n, f"{n} helper agents started in one day, on {_day(day)}")
    texts = [own_text(ev.get("text")) or "" for s in sessions for ev in prompts_of(s)]
    better, thanks = sum(bool(BETTER_RX.search(t)) for t in texts), sum(bool(THANKS_RX.search(t)) for t in texts)
    if better >= 10:
        add("better_and_thanks", better, f"{better} prompts with the word \"better\", {thanks} with a thank-you")
    quiet = _quiet_hours(year_times) if len(year_times) >= MIN_YEAR_PROMPTS else None
    if quiet and quiet[1] >= 4:
        add("quiet_hours", 0, f"0 prompts between {_clock(quiet[0])} and {_clock(quiet[0] + quiet[1])}", "the year so far")
    steps = sum(ev.get("k") == "tool" and not ev.get("sub") for s in sessions for ev in s["events"])
    if texts and steps / len(texts) >= 5:
        n = round(steps / len(texts))
        add("steps_per_prompt", n, f"{n} agent steps for every prompt you sent")
    return out
