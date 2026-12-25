"""The habit in front of the type, as in "The Impatient Orchestrator": the one number furthest past its cut-off.

The labels, cut-offs and card lines are in contract/types.json, for the server and the page to share. Every number comes
from the payload, so a title adds nothing to the upload. Once there are enough pages, the server can compare each number
with everyone else's instead of with its cut-off.
"""
from __future__ import annotations

from .allowlists import TYPES
from .estimate import about
from .stats import EARLY_HOURS, NIGHT_HOURS

HABITS = TYPES["habits"]
LUNCH_HOURS = (12, 13)
# The agents whose logs say when the person pressed stop, and when they cleared the chat. From any other agent a zero means
# "not recorded", so its prompts and sessions are left out of those two shares.
STOPS_RECORDED = {"claude-code", "codex", "opencode", "gemini-cli"}
CLEARS_RECORDED = {"claude-code"}


def _share(part, whole, least: int) -> float | None:
    """part / whole, or None when it isn't recorded or there is too little to go on."""
    return part / whole if part is not None and whole and whole >= least else None


def _recent(p: dict, key: str, agents: set[str] | None = None) -> int:
    return sum(a["recent"][key] for a in p["agents"] if agents is None or a["agent"] in agents)


def _length(minutes: int) -> str:
    return f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


def measure(p: dict) -> dict[str, tuple]:
    """{habit: (the number its cut-off is for, the number to show)}. The first is None when there is too little to tell."""
    hours, days, fun, prompts = p["clock"]["hours"], p["clock"]["weekdays"], p["fun"], _recent(p, "prompts")
    claude = next((a["year"] for a in p["agents"] if a["agent"] == "claude-code"), {})
    longest, polite = p["sessions"]["longest_minutes"], fun["please"] + fun["thanks"]
    # an upload's `activity` also holds the days of logs that miss part of the year
    streak = max(p["streaks"]["longest"], (p.get("activity") or {}).get("longest_streak") or 0)
    words = _share(p["code"]["words_typed"], prompts, 100)
    pace = None if words is None else f"{words:.0f}" if words >= 2 else f"{words:.1f}"

    def of_all(some: int) -> tuple:
        share = _share(some, sum(hours), 200)
        return share, f"{100 * (share or 0):.0f}%"

    return {
        "night_owl": of_all(sum(hours[h] for h in NIGHT_HOURS)),
        "early_bird": of_all(sum(hours[h] for h in EARLY_HOURS)),
        "lunch_break": of_all(sum(hours[h] for h in LUNCH_HOURS)),
        "weekend": of_all(days[5] + days[6]),
        "polite": (_share(polite, prompts, 100), polite),
        "ruthless": (int(fun["thanks"] == 0) if prompts >= 500 else None, prompts),
        "shouty": (_share(fun["shouts"], prompts, 100), fun["shouts"]),
        # only Claude Code counts what was queued, so it is compared with Claude Code's own prompts
        "impatient": (_share(claude.get("queued_messages"), claude.get("prompts"), 200), claude.get("queued_messages")),
        "trigger_happy": (_share(p["redirects"]["interrupts"], _recent(p, "prompts", STOPS_RECORDED), 100), p["redirects"]["interrupts"]),
        "marathon": (longest if prompts >= 100 else None, _length(longest)),
        # an Investigator asks questions already
        "curious": (None if p["type"]["primary"] == "investigator" else _share(fun["questions"], prompts, 100), fun["questions"]),
        "terse": (words, pace),
        "novelist": (words, pace),
        "fresh_start": (_share(fun["clears"], _recent(p, "sessions", CLEARS_RECORDED), 20), fun["clears"]),
        "unbroken": (streak or None, streak),
    }


def _over_the_year(p: dict) -> dict[str, str | None]:
    """The numbers to show once the page fills in the missing months, by the server's rules. A habit is still picked on
    the last 30 days, so its line goes when the year says otherwise."""
    e = p.get("estimates")
    if not e:
        return {}
    counts, f, plus = p["totals"] or p, e["fun"], p["activity"]["at_least"]

    def logged(n: int, counted: int) -> str:
        if e["counted"] or n <= counted:
            return f"{n:,}{'+' if plus and e['counted'] and n >= 10 else ''}"
        return f"~{about(n, counted):,}"

    def guessed(n: int, counted: int, part: int | None = None) -> str:
        return f"~{about(n, counted, part):,}" if n > counted else f"{n:,}"

    was = counts["fun"]
    polite = f["please"] + f["thanks"]
    if not e["counted"]:
        polite = about(f["please"], was["please"]) + about(f["thanks"], was["thanks"])
    return {
        "polite": f"~{polite:,}" if not e["counted"] and polite > was["please"] + was["thanks"] else logged(polite, polite),
        "shouty": logged(f["shouts"], was["shouts"]), "curious": logged(f["questions"], was["questions"]),
        "fresh_start": guessed(f["clears"], was["clears"]),
        "trigger_happy": guessed(e["redirects"]["interrupts"], counts["redirects"]["interrupts"],
                                 sum(e["redirects"].values()) - sum(counts["redirects"].values())),
        "ruthless": None if f["thanks"] else f"{e['prompts']:,}{'+' if plus else ''}",
        "marathon": _length(counts["sessions"]["longest_minutes"]),
    }


def pick(p: dict) -> dict | None:
    """The habit furthest past its cut-off, as {id, label, line}, or None when no number gets there. A tie goes to the first."""
    best, top = None, 0.0
    year = _over_the_year(p)
    for key, (value, shown) in measure(p).items():
        if value is None:
            continue
        h = HABITS[key]
        score = h["cutoff"] / max(value, 0.1) if h.get("lower_is_stronger") else value / h["cutoff"]
        if score >= 1 and score > top:
            n = year.get(key, f"{shown:,}" if isinstance(shown, int) else shown)
            best, top = {"id": key, "label": h["label"], "line": h["line"].replace("{n}", n) if n else None}, score
    return best


def title(p: dict) -> dict:
    """The title and the line under it. Without a strong habit it is the type alone, and there is no line."""
    kind, habit = TYPES["types"][p["type"]["primary"]], pick(p)
    if not habit:
        return {"title": kind["name"], "title_line": None}
    return {"title": f"The {habit['label']} {kind['short']}", "title_line": habit["line"]}
