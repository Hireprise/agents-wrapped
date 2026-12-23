"""How the last 30 days compare with published figures and public source code, for the local report.

Every comparison names its source and says what was estimated. Ranks come from a log-normal spread fitted to the
published figures, so they say "estimated" and nobody below the top 25% gets one. Word counts, prices and multiples
all lean low, so no claim is bigger than the count behind it. None of it is uploaded.
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import date

from .allowlists import model_slug
from .stats import local_day, prompts_of

SOURCES = {
    "typing": ("Dhakal et al., 2018", "168,000 people typed 52 words a minute on average.",
               "https://www.cam.ac.uk/research/news/what-makes-a-faster-typist"),
    "wikipedia": ("Wikipedia, 2025", "All English Wikipedia articles hold just over 5 billion words.",
                  "https://en.wikipedia.org/wiki/Wikipedia:Size_of_Wikipedia"),
    "code": ("Published source code", "Every line of every source file, counted by Agent Wrapped: MS-DOS 1.25 and 2.0, Wolfenstein 3D, DOOM, "
             "Quake, Quake III Arena and the Apollo 11 guidance computer.", "https://github.com/chrislgarry/Apollo-11"),
    "cursor": ("Cursor, 2026", "Lines added per developer per week in Cursor, May 2026: median 712, mean 8.6K.",
               "https://cursor.com/insights/developer-habits"),
    "claude_cost": ("Anthropic, 2026", "Claude Code averages around $13 per developer per active day, and stays below $30 for 90% of users.",
                    "https://code.claude.com/docs/en/costs"),
    "turns": ("Anthropic, 2026", "The median Claude Code turn lasts about 45 seconds; the 99.9th percentile is over 45 minutes.",
              "https://www.anthropic.com/research/measuring-agent-autonomy"),
    "altman": ("Sam Altman, 2025", "Asked what people saying please and thank you costs OpenAI: \"Tens of millions of dollars well spent.\"",
               "https://www.aol.com/sam-altman-says-please-thank-181152056.html"),
}

TYPING_WPM, WIKIPEDIA_WORDS, WORK_YEAR_H = 52, 5_000_000_000, 2080
# Claude's tokenizer splits the same text into about 30% more tokens than most.
WORDS_PER_TOKEN, CLAUDE_WORDS_PER_TOKEN = 0.75, 0.58
CLAUDE_FAMILIES = ("opus-", "sonnet-", "haiku-", "fable-")
# $ per million tokens: input, output, cache read, 5-minute cache write (platform.claude.com, 23 December 2026).
PRICES = {
    "fable-5.2": (8, 40, 0.20, 10), "fable-5.1": (10, 50, 0.25, 12.5), "fable-5": (10, 50, 1, 12.5),
    **dict.fromkeys(("opus-5.6", "opus-5.5"), (4, 20, 0.20, 5)),
    **dict.fromkeys(("opus-5", "opus-4.8", "opus-4.7", "opus-4.6", "opus-4.5"), (5, 25, 0.50, 6.25)),
    **dict.fromkeys(("sonnet-5.6", "sonnet-5.5"), (2, 10, 0.10, 2.5)),
    "sonnet-5": (2, 10, 0.20, 2.5), "sonnet-4.6": (3, 15, 0.30, 3.75),
    "haiku-5.5": (0.10, 0.50, 0.01, 0.125), "haiku-4.5": (1, 5, 0.10, 1.25),
}
# (name, lines in the released source); the website's code card uses the same counts.
CODEBASES = [("MS-DOS 1.25", 13_580), ("Wolfenstein 3D", 42_178), ("MS-DOS 2.0", 51_686), ("DOOM", 54_640), ("Quake", 119_308),
             ("Apollo 11", 130_186), ("Quake III Arena", 332_692)]
# Log-normal spreads fitted to the published figures: (median, sigma).
CLAUDE_DAY_COST = (30 / math.exp(1.2816 ** 2), 1.2816)
CURSOR_WEEK_LINES = (712, math.sqrt(2 * math.log(8600 / 712)))
TURN_MEDIAN_S, TURN_P999_S = 45, 45 * 60
TOP_STEPS = (1, 2, 3, 5, 10, 15, 20, 25)
AWAY_S = 30 * 60


def token_mix(session: dict) -> list[tuple[str, dict]]:
    """(model, its share of the tokens) for a session and its subagents; logs keep tokens per session, so replies split them."""
    out = []
    for part in (session.get("replies"), session.get("subagent_replies")):
        if not part:
            continue
        replies = Counter()
        for raw, n in (part.get("models") or {}).items():
            replies[model_slug(raw)] += n
        total = sum(replies.values())
        tokens = part.get("tokens") or {}
        out += [(m, {k: (v or 0) * n / total for k, v in tokens.items()}) for m, n in replies.items() if n]
    return out


def words_of(tokens: Counter) -> float:
    return sum(n * (CLAUDE_WORDS_PER_TOKEN if m.startswith(CLAUDE_FAMILIES) else WORDS_PER_TOKEN) for m, n in tokens.items())


def claude_cost(sessions: list[dict]) -> float:
    """Claude Code's tokens at list prices; a model without a listed price is left out."""
    total = 0.0
    for s in sessions:
        if s.get("tool") != "claude-code":
            continue
        for m, t in token_mix(s):
            p = PRICES.get(m)
            if p:
                total += sum(t.get(k, 0) * price for k, price in zip(("input", "output", "cache_read", "cache_write"), p)) / 1e6
    return total


def top_percent(x: float, median: float, sigma: float) -> int | None:
    share = 0.5 * math.erfc((math.log(x) - math.log(median)) / sigma / math.sqrt(2))
    return next((s for s in TOP_STEPS if 100 * share <= s), None)


def span(hours: float) -> str:
    """Hours as full-time work: 'almost 6 years', '3 months', 'over 6 work weeks'."""
    for size, unit, least in ((WORK_YEAR_H, "year", 1), (WORK_YEAR_H / 12, "month", 3), (40, "work week", 1), (8, "workday", 1)):
        n = hours / size
        if n >= least:
            r = round(n)
            word = f"{r} {unit}{'s' if r != 1 else ''}"
            return f"almost {word}" if n < r else (f"over {word}" if n - r >= 0.1 else word)
    r = max(1, round(hours))
    return f"{r} hour{'s' if r != 1 else ''}"


def times(x: float) -> str:
    """Rounded down, so a claim is never bigger than the count: 1.26 -> '1¼', 12.8 -> '12'."""
    if x >= 10:
        return f"{int(x):,}"
    whole, q = int(x), int((x - int(x)) * 4)
    return f"{whole or ''}{['', '¼', '½', '¾'][q]}" or "0"


def duration(seconds: float) -> str:
    h, m, s = int(seconds // 3600), int(seconds % 3600 // 60), int(seconds % 60)
    if h:
        return f"{h} h {m} min"
    return f"{m} min {s} s" if m and m < 10 and s else f"{m} min" if m else f"{s} s"


def famous_code(lines: int) -> tuple[str, int]:
    """(the claim, the lines it is measured against): the biggest famous program, or pair of them, the agents out-wrote."""
    name, size = CODEBASES[-1]
    if lines >= 2 * size:
        return f"More code than {name}, {lines // size} times over", size
    fit = [((name,), n) for name, n in CODEBASES if n <= lines]
    pairs = [((b, a), m + n) for i, (a, m) in enumerate(CODEBASES) for b, n in CODEBASES[i + 1:] if m + n <= lines]
    if not fit:
        name, size = CODEBASES[0]
        return f"About {int(100 * lines / size)}% of the code in {name}", size
    best = max(n for _, n in fit + pairs)
    # One program reads better than a pair that is barely bigger.
    names, size = max([c for c in fit if c[1] >= 0.9 * best] or pairs, key=lambda c: c[1])
    return f"More code than {' and '.join(names)}{' combined' if len(names) > 1 else ''}", size


def claude_turns(sessions: list[dict]) -> list[float]:
    """Seconds from each prompt to the agent's last step before the next one, cut at a pause of over 30 minutes."""
    seen, out = set(), []
    for s in sessions:
        if s.get("tool") != "claude-code":
            continue
        evs = sorted((e for e in s["events"] if e.get("t")), key=lambda e: e["t"])
        for i, ev in enumerate(evs):
            # A resumed session repeats earlier turns in its own file.
            if ev.get("k") != "human" or round(ev["t"], 1) in seen:
                continue
            seen.add(round(ev["t"], 1))
            last = ev["t"]
            for nxt in evs[i + 1:]:
                if nxt.get("k") == "human" or nxt["t"] - last > AWAY_S:
                    break
                last = nxt["t"]
            if last > ev["t"]:
                out.append(last - ev["t"])
    return sorted(out)


def compare(sessions: list[dict], payload: dict) -> list[dict]:
    """Every comparison that applies, each as {claim, how, source}, the most shareable first."""
    out = []

    def add(claim: str, how: str, source: str) -> None:
        out.append({"claim": claim, "how": how, "source": source})

    written, reread = Counter(), Counter()
    for s in sessions:
        for m, t in token_mix(s):
            written[m] += t.get("output", 0)
            reread[m] += t.get("cache_read", 0)
    days: dict[str, set[date]] = {}
    for s in sessions:
        days.setdefault(s.get("tool") or "", set()).update(local_day(ev["t"]) for ev in prompts_of(s) if ev.get("t"))
    every_day = set().union(*days.values()) if days else set()

    added = payload["code"]["lines_added"]
    if added >= 1000:
        claim, size = famous_code(added)
        add(claim, f"{added:,} lines added by your agents, against {size:,} in the released source.", "code")
        weeks = max(7, (max(every_day) - min(every_day)).days + 1) / 7 if every_day else 1
        per_week = added / weeks
        if per_week >= 3 * CURSOR_WEEK_LINES[0]:
            top = top_percent(per_week, *CURSOR_WEEK_LINES)
            add(f"As many lines as {int(per_week / CURSOR_WEEK_LINES[0]):,} typical developers",
                f"{per_week:,.0f} lines a week, against 712 for the median Cursor developer." + (f" Estimated top {top}%." if top else ""), "cursor")

    cost, active = claude_cost(sessions), len(days.get("claude-code") or ())
    if cost and active:
        per_day = cost / active
        top = top_percent(per_day, *CLAUDE_DAY_COST)
        add(f"Estimated top {top}% of Claude Code users" if top else f"About ${per_day:,.2f} of Claude Code a day",
            f"Your tokens at API list prices come to about ${cost:,.0f}, or ${per_day:,.2f} a day over {active} active days, against about $13 "
            "for the average developer. It measures usage; a subscription costs less.", "claude_cost")

    words = words_of(written)
    if words >= 1000:
        hours = words / TYPING_WPM / 60
        add(f"{span(hours).capitalize()} of typing", f"Your agents wrote about {words:,.0f} words, thinking included. At 52 words a minute that is {hours:,.0f} hours at a keyboard.", "typing")
    pages = words_of(reread) / WIKIPEDIA_WORDS
    if pages >= 0.25:
        add(f"English Wikipedia, {times(pages)} times over" if pages >= 1.25 else "All of English Wikipedia" if pages >= 1 else f"{times(pages)} of English Wikipedia",
            f"The context your agents re-read adds up to about {words_of(reread) / 1e9:,.1f} billion words.", "wikipedia")

    turns = claude_turns(sessions)
    if turns:
        longest, median = turns[-1], turns[len(turns) // 2]
        if longest >= TURN_P999_S:
            add(f"{duration(longest)} on one prompt", "Your longest Claude Code turn ran longer than 99.9% of turns.", "turns")
        elif median >= 2 * TURN_MEDIAN_S:
            add(f"Turns {times(median / TURN_MEDIAN_S)}× longer than usual", f"Your median Claude Code turn runs {duration(median)}, against about 45 seconds.", "turns")

    please, thanks = payload["fun"]["please"], payload["fun"]["thanks"]
    if please or thanks:
        add(f"{please:,} please, {thanks:,} thank you", "Your share of a famously expensive habit.", "altman")
    return out
