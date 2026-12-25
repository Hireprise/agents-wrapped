"""Claude Code's own statistics (~/.claude/stats-cache.json), the file behind the Stats tab of /usage.

Claude Code deletes conversations after 30 days but keeps this file, so it can hold a whole year of token counts and
active days. It is written only when that tab is opened, so it can be missing, old or have gaps. Only dates, counts and
model names are read from it: the session id it also holds is never touched. `/usage` itself is never run, because
what it prints includes file paths and the names of skills.
"""
from __future__ import annotations

import json
import os
import statistics
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from ..engine.pp_common import parse_ts
from .claude_year import config_dir

# Versions before 2.1.354 could save counts two or three times too high, so the file has to agree with a fresh count.
AGREES = (0.8, 1.25)


def _day(v) -> date | None:
    try:
        d = date.fromisoformat(v[:10]) if isinstance(v, str) else None
    except ValueError:
        return None
    return d if d and 2000 <= d.year < 2100 else None


def _count(v) -> int:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 10**15 else 0


def _rows(j: dict, key: str) -> list[dict]:
    return [r for r in j[key] if isinstance(r, dict)] if isinstance(j.get(key), list) else []


def read() -> dict | None:
    """{active (days), messages ({day: count}), started (chats, {day: count}), tokens ({day: {model: count}}), models ({model:
    lifetime count}), first (day)}; None without the file."""
    try:
        with open(os.path.join(config_dir(), "stats-cache.json"), encoding="utf-8") as fh:
            j = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(j, dict):
        return None
    messages: Counter = Counter()
    started: Counter = Counter()
    for r in _rows(j, "dailyActivity"):
        d = _day(r.get("date"))
        if d and _count(r.get("messageCount")):
            messages[d] += _count(r["messageCount"])
            started[d] += _count(r.get("sessionCount"))
    tokens: dict[date, Counter] = {}
    for r in _rows(j, "dailyModelTokens"):
        d, by_model = _day(r.get("date")), r.get("tokensByModel")
        if d and isinstance(by_model, dict):
            tokens.setdefault(d, Counter()).update({str(m): _count(n) for m, n in by_model.items() if _count(n)})
    models: Counter = Counter()
    for m, u in (j["modelUsage"].items() if isinstance(j.get("modelUsage"), dict) else ()):
        if isinstance(u, dict):
            models[str(m)] += sum(_count(u.get(k)) for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"))
    first = parse_ts(j.get("firstSessionDate"))
    return {"active": set(messages), "messages": messages, "started": started, "tokens": tokens, "models": models, "first": datetime.fromtimestamp(first).date() if first else None}


def active_days(stats: dict | None, prompted: set[date], w: dict, utc_offset_s: float, busy: set[date] = frozenset()) -> set[date]:
    """The days before the last 30 on which Claude Code was used, that no prompt log shows.

    Versions before 2.1.330 saved UTC days. Where such a day may be the evening or morning of a day counted already,
    it is left out, so no day counts twice. A file with a recent day on which nobody used Claude Code counts scripts too,
    and is left out whole; `busy` holds the days of any chat, such as those on which an agent only worked on past midnight.
    """
    if not stats:
        return set()
    step = timedelta(days=(utc_offset_s > 0) - (utc_offset_s < 0))
    unseen = {d for d in stats["active"] if d not in prompted and (not step or d + step not in prompted)}
    unseen -= busy
    if any(w["recent_from"] < d < w["end_day"] for d in unseen):
        return set()
    older = {d for d in unseen if date(w["year"], 1, 1) <= d < w["recent_from"]}
    # In a run of days, the one at the edge may be only the spill of its neighbour.
    return {d for d in older if not (step and d + step in older and d - step not in older)}


def whole_days(stats: dict | None, mine: dict[date, int], chats: list[set[date]], w: dict) -> dict[date, int]:
    """{day: messages} for the days before the last 30 that the file saw in full, or nothing when it can't be trusted.

    `mine` is our own count of the same messages from the conversations on disk, and has to agree on the last 30 days.
    The file sees only the chats that still exist when the Stats tab is opened. `chats` holds the days of each chat in the
    prompt log: where fewer began on a day than it says, that day is left out, and so are the days those chats went on for.
    """
    if not stats:
        return {}
    both = [stats["messages"][d] / n for d, n in mine.items() if n and w["recent_from"] <= d < w["end_day"] and d in stats["messages"]]
    if not both or not AGREES[0] <= statistics.median(both) <= AGREES[1]:
        return {}
    began = Counter(min(days) for days in chats)
    missed = {d for d, n in began.items() if stats["started"][d] < AGREES[0] * n}
    unsure = set().union(*(days for days in chats if min(days) in missed))
    return {d: n for d, n in stats["messages"].items() if date(w["year"], 1, 1) <= d < w["recent_from"] and d not in unsure}


def tokens(replies: dict, stats: dict | None, w: dict) -> dict | None:
    """{from, to, models ({model: tokens}), saved (whether older counts came from the file), days (those the file gave)}
    for the year so far.

    `replies` is our own count from the conversations still on disk ({id: (time, model, tokens)}), and always gives the
    last 30 days. The file adds the days before them, once it agrees with our count on the days both have.
    """
    # In January the last 30 days begin in the year before, and every agent's tokens count from there.
    start, recent = min(date(w["year"], 1, 1), w["recent_from"]), w["recent_from"]
    mine: dict[date, Counter] = {}
    spill: dict[date, Counter] = {}  # our own tokens again, on the UTC day where it isn't the local one
    for t, model, n in replies.values():
        d, utc = datetime.fromtimestamp(t).date(), datetime.fromtimestamp(t, timezone.utc).date()
        if start <= d <= w["end_day"] and n:
            mine.setdefault(d, Counter())[model] += n
            if utc != d:
                spill.setdefault(utc, Counter())[model] += n
    days, undated, first = dict(mine), Counter(), None
    if stats:
        both = [sum(stats["tokens"][d].values()) / sum(mine[d].values()) for d in mine if recent <= d < w["end_day"] and d in stats["tokens"]]
        if both and AGREES[0] <= statistics.median(both) <= AGREES[1]:
            for d, saved in stats["tokens"].items():
                got = saved - spill.get(d, Counter())  # a day saved in UTC may hold work that we count on the day beside it
                if start <= d < recent and sum(got.values()) > sum(mine.get(d, Counter()).values()):
                    days[d] = got
            if stats["first"] and start <= stats["first"] < recent:
                # What the file counted before it kept a count per day: all from this year, since the first session was.
                undated = stats["models"].copy()
                for got in stats["tokens"].values():
                    undated.subtract(got)
                undated = +undated
                first = stats["first"] if undated else None
    if not days:
        return None
    total = sum(days.values(), Counter()) + undated
    from_file = {d for d in days if days[d] is not mine.get(d)} | ({d for d in stats["active"] if d not in stats["tokens"]} if undated else set())
    return {"from": min([*days, *([first] if first else [])]), "to": max(days), "models": total,
            "saved": bool(from_file or undated), "days": from_file}
