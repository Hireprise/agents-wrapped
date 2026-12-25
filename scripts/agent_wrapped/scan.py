"""Find each agent's logs and read them: the last 30 days in full, and the year's prompt times."""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

from .engine import pp_claude, pp_codex
from .readers import antigravity, claude_year, codex_year, cursor, gemini, opencode
from .stats import local_day, prompts_of

AGENTS = ["claude-code", "codex", "cursor", "opencode", "gemini-cli", "antigravity"]
LABELS = {"claude-code": "Claude Code", "codex": "Codex", "cursor": "Cursor", "opencode": "OpenCode", "gemini-cli": "Gemini CLI",
          "antigravity": "Antigravity CLI"}
RECENT_DAYS = 30
COMPLETE_LOG_SHARE = 0.8


def midnight(d: date) -> float:
    return datetime(d.year, d.month, d.day).timestamp()


def windows(now: float | None = None, year: int | None = None) -> dict:
    """The recent window is the last 30 days to today; the year window starts on 1 January."""
    today = datetime.fromtimestamp(now or time.time()).date()
    year = year or (today.year - 1 if (today.month == 1 and today.day <= 10) else today.year)
    end_day = min(today, date(year, 12, 31))
    recent_from = end_day - timedelta(days=RECENT_DAYS - 1)
    return {"year": year, "today": today, "end_day": end_day, "recent_from": recent_from,
            "recent_cutoff": midnight(recent_from), "year_start": midnight(date(year, 1, 1)),
            "end": midnight(end_day + timedelta(days=1))}


def _clip(sessions: list[dict], end: float) -> list[dict]:
    """Interactive sessions only, with undated events and anything after the window dropped."""
    out = []
    for s in sessions:
        if s.get("script"):
            continue
        evs = [ev for ev in s["events"] if ev.get("t") is not None and ev["t"] < end]
        if any(ev.get("k") == "human" for ev in evs):
            out.append(dict(s, events=evs))
    return out


def fill_recent(logged: list[float], recent: list[float]) -> list[float]:
    """The year's prompt times, taking each day from whichever log saw more of it, so no prompt counts twice."""
    days: dict[date, tuple[list[float], list[float]]] = {}
    for i, times in enumerate((logged, recent)):
        for t in times:
            days.setdefault(local_day(t), ([], []))[i].append(t)
    return sorted(t for a, b in days.values() for t in (a if len(a) >= len(b) else b))


def scan(only: list[str] | None = None, now: float | None = None, year: int | None = None, progress=None) -> dict:
    w = windows(now, year)
    say = progress or (lambda _msg: None)
    found: dict[str, dict] = {}
    want = lambda a: not only or a in only  # noqa: E731

    root = pp_claude.find_root() if want("claude-code") else None
    if root:
        say("Reading Claude Code logs")
        sessions = _clip(pp_claude.read_all(root, w["recent_cutoff"]), w["end"])
        hist = claude_year.read_history(w["year_start"], w["end"])
        counters = claude_year.read_counters()
        found["claude-code"] = {
            "sessions": sessions, "year_times": hist["times"] if hist else [], "no_year_log": not hist,
            "coverage_start": hist["earliest"] if hist else None,
            "year": {"first_use": counters.get("first_use"), "prompts": len(hist["times"]) if hist else None,
                     "sessions": hist["sessions"] if hist else None, "launches": counters.get("launches"),
                     "projects": counters.get("projects"), "queued_messages": counters.get("queued_messages"),
                     "source": "history" if hist else ("counters" if counters else None)},
            "note": None,
        }

    roots = pp_codex.find_root() if want("codex") else []
    if roots:
        say("Reading Codex logs")
        sessions = _clip(pp_codex.read_all(roots, w["recent_cutoff"]), w["end"])
        yr = codex_year.prompt_times(roots, w["year_start"])
        times = [t for t in yr["times"] if t < w["end"]]
        found["codex"] = {
            "sessions": sessions, "year_times": times, "coverage_start": yr["earliest"],
            "year": {"first_use": None, "prompts": len(times), "sessions": yr["sessions"], "launches": None,
                     "projects": None, "queued_messages": None, "source": "sessions"},
            "note": (f"{yr['unreadable']} compressed Codex sessions were skipped; install the zstandard package "
                     "or use Python 3.14 to include them.") if yr.get("unreadable") else None,
        }

    if want("cursor") and cursor.find_db():
        say("Reading Cursor history")
        got = cursor.read_all(w["recent_cutoff"], w["year_start"])
        times = [t for t in got["year_times"] if t < w["end"]]
        found["cursor"] = {
            "sessions": _clip(got["sessions"], w["end"]), "year_times": times,
            "coverage_start": min(times) if times else None,
            "year": {"first_use": None, "prompts": len(times), "sessions": None, "launches": None, "projects": None,
                     "queued_messages": None, "source": "sessions"},
            "note": got.get("skipped"),
        }

    if want("opencode") and opencode.find_dbs():
        say("Reading OpenCode history")
        got = opencode.read_all(w["recent_cutoff"], w["year_start"])
        times = [t for t in got["year_times"] if t < w["end"]]
        found["opencode"] = {
            "sessions": _clip(got["sessions"], w["end"]), "year_times": times, "coverage_start": min(times) if times else None,
            "year": {"first_use": None, "prompts": len(times), "sessions": got["year_sessions"], "launches": None,
                     "projects": None, "queued_messages": None, "source": "sessions"},
            "note": got["skipped"],
        }

    if want("gemini-cli") and gemini.roots():
        say("Reading Gemini CLI logs")
        got = gemini.read_all(w["recent_cutoff"], w["year_start"])
        times = [t for t in got["year_times"] if t < w["end"]]
        found["gemini-cli"] = {
            "sessions": _clip(got["sessions"], w["end"]), "year_times": times, "coverage_start": got["earliest"],
            "year": {"first_use": None, "prompts": len(times), "sessions": got["year_sessions"], "launches": None,
                     "projects": None, "queued_messages": None, "source": "history"},
            "note": None,
        }

    if want("antigravity") and antigravity.root():
        say("Reading Antigravity CLI logs")
        got = antigravity.read_all(w["recent_cutoff"], w["year_start"])
        times = [t for t in got["year_times"] if t < w["end"]]
        found["antigravity"] = {
            "sessions": _clip(got["sessions"], w["end"]), "year_times": times, "coverage_start": got["earliest"],
            "year": {"first_use": None, "prompts": len(times), "sessions": got["year_sessions"], "launches": None,
                     "projects": None, "queued_messages": None, "source": "sessions"},
            "note": "Antigravity doesn't keep model or token counts in a readable form, so those cards leave it out.",
        }

    # The year is read from lighter logs than the last 30 days, and those can miss prompts that the sessions hold: only
    # the terminal writes Claude Code's. One that misses many recent prompts misses earlier ones too, so it is partial.
    # Those logs are read from 1 January, so in January only this year's prompts can be looked for in them.
    since = max(w["recent_cutoff"], w["year_start"])
    for agent, got in found.items():
        recent = [ev["t"] for s in got["sessions"] for ev in prompts_of(s)]
        logged = sum(t >= since for t in got["year_times"])
        got["year_partial"] = got.pop("no_year_log", False) or logged < COMPLETE_LOG_SHARE * sum(t >= since for t in recent)
        if got["year_partial"]:
            why = " is missing many of your recent prompts" + (" (only the terminal writes it)" if agent == "claude-code" else "")
            why = f"{LABELS[agent]}'s log of the year{why}" if got["year_times"] else f"{LABELS[agent]} has no log of the year here"
            got["note"] = " ".join(x for x in (f"{why}, so the year cards count only its last 30 days.", got["note"]) if x)
            got["year"]["sessions"] = None
        times = [t for t in fill_recent(got["year_times"], recent) if t >= w["year_start"]]
        got["year_times"] = times
        if times:
            got["coverage_start"] = min(got["coverage_start"] or times[0], times[0])
        if got["year"]["prompts"] is not None:
            got["year"]["prompts"] = len(times)
    return {"window": w, "agents": found}


def summary(result: dict) -> list[dict]:
    """One line per agent found, for the "Found Claude Code: 111 sessions" step. Counts only."""
    out = []
    for a in AGENTS:
        got = result["agents"].get(a)
        if not got:
            continue
        prompts = sum(1 for s in got["sessions"] for ev in s["events"] if ev.get("k") == "human" and ev.get("via") in ("prompt", "queued", "command"))
        out.append({"agent": a, "label": LABELS[a], "sessions": len(got["sessions"]), "prompts": prompts,
                    "year_prompts": len(got["year_times"]), "note": got.get("note")})
    return out
