"""How a person's numbers compare with the rest of the world, from published figures and public source code.

Every comparison names its source (SOURCES, shown on the card and listed in the report). Ranks are estimates: a
log-normal spread fitted to the published average and percentile, so a card says "est." and never ranks anyone below
the top 25%. Word counts use a conservative words-per-token ratio, so the human equivalents err on the small side.
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import date

SOURCES = {
    "typing": ("Dhakal et al., 2018", "168,000 people typed 52 words a minute on average (Observations on Typing from 136 Million Keystrokes, CHI 2018).",
               "https://www.cam.ac.uk/research/news/what-makes-a-faster-typist"),
    "wikipedia": ("Wikipedia, 2025", "All English Wikipedia articles hold just over 5 billion words (November 2025).",
                  "https://en.wikipedia.org/wiki/Wikipedia:Size_of_Wikipedia"),
    "code": ("public source code", "Lines in each program's released source code, counted by Agent Wrapped: MS-DOS 1.25 and 2.0 (Microsoft), "
             "Wolfenstein 3D, DOOM, Quake and Quake III Arena (id Software), the Apollo 11 guidance computer (Comanche055 and Luminary099).",
             "https://github.com/chrislgarry/Apollo-11"),
    "cursor": ("Cursor, 2026", "Lines added per developer per week in Cursor, May 2026: median 712, mean 8.6K (Developer Habits).",
               "https://cursor.com/insights/developer-habits"),
    "claude_cost": ("Anthropic, 2026", "Claude Code across enterprise deployments: about $13 per developer per active day, under $30 for 90% "
                    "of users (Manage costs effectively). Your usage is priced at today's API list prices.",
                    "https://code.claude.com/docs/en/costs"),
    "turns": ("Anthropic, 2026", "Interactive Claude Code: the median turn lasts about 45 seconds; the 99.9th percentile is over 45 minutes "
              "(Measuring agent autonomy, Feb 2026).", "https://www.anthropic.com/research/measuring-agent-autonomy"),
    "altman": ("Sam Altman, 2025", "On X, 16 April 2025, asked what people saying please and thank you costs OpenAI: "
               "\"Tens of millions of dollars well spent.\"", "https://www.aol.com/sam-altman-says-please-thank-181152056.html"),
}

TYPING_WPM, WIKIPEDIA_WORDS, WORK_YEAR_H = 52, 5_000_000_000, 2080
# words per token: about 3/4 for most tokenizers, fewer for Claude's newer one (about 30% more tokens for the same text)
WORDS_PER_TOKEN, CLAUDE_WORDS_PER_TOKEN = 0.75, 0.58
CLAUDE_FAMILIES = ("Opus", "Sonnet", "Haiku", "Fable")
# $ per million tokens: input, output, cache read, cache write (5-minute), from Anthropic's pricing page, December 2026
PRICES = {"Opus": (4, 20, 0.20, 5), "Sonnet": (2, 10, 0.10, 2.5), "Haiku": (0.10, 0.50, 0.01, 0.125), "Fable": (8, 40, 0.20, 10)}
# (name on a card, year, lines in the released source)
CODEBASES = [("MS-DOS 1.25", 1982, 13_580), ("Wolfenstein 3D", 1992, 42_178), ("MS-DOS 2.0", 1983, 51_686), ("DOOM", 1993, 54_640),
             ("Quake", 1996, 119_308), ("Apollo 11", 1969, 130_186), ("Quake III Arena", 1999, 332_692)]
LONG_NAMES = {"Apollo 11": "the Apollo 11 moon-landing computer"}
# log-normal spreads fitted to published figures: (median, sigma)
CLAUDE_DAY_COST = (30 / math.exp(1.2816 ** 2), 1.2816)            # mean ~$13, 90th percentile $30
CURSOR_WEEK_LINES = (712, math.sqrt(2 * math.log(8600 / 712)))   # median 712, mean 8.6K
TURN_MEDIAN_S, TURN_P999_S = 45, 45 * 60
TOP_STEPS = (1, 2, 3, 5, 10, 15, 20, 25)


def words_per_token(model: str) -> float:
    return CLAUDE_WORDS_PER_TOKEN if model.startswith(CLAUDE_FAMILIES) else WORDS_PER_TOKEN


def claude_value(usage: list[dict], model_name) -> float:
    """Claude Code usage priced at list prices; a session's tokens are split over its models by their output."""
    total = 0.0
    for u in usage:
        if u.get("agent") != "claude-code":
            continue
        mix = Counter({model_name(k): v for k, v in u["out_by_model"].items() if k and v})
        n = sum(mix.values())
        t = u["tokens"]
        for m, c in mix.items():
            fam = next((f for f in PRICES if m.startswith(f)), None)
            if fam:
                p = PRICES[fam]
                total += c / n * (t.get("input", 0) * p[0] + t.get("output", 0) * p[1] + t.get("cache_read", 0) * p[2]
                                  + t.get("cache_write", 0) * p[3]) / 1e6
    return total


def top_share(x: float, median: float, sigma: float) -> float:
    """The share of people above x on a log-normal spread."""
    z = (math.log(x) - math.log(median)) / sigma
    return 0.5 * math.erfc(z / math.sqrt(2))


def top_label(share: float) -> int | None:
    return next((s for s in TOP_STEPS if 100 * share <= s), None)


def span(hours: float) -> str:
    """Hours as full-time work: 'almost 6 years', '3 months', 'over 6 work weeks'."""
    for size, unit, least in ((WORK_YEAR_H, "year", 1), (WORK_YEAR_H / 12, "month", 3), (40, "work week", 1), (8, "workday", 1)):
        n = hours / size
        if n >= least:
            r = round(n)
            word = f"{r} {unit}{'s' if r != 1 else ''}"
            return f"almost {word}" if n < r else (f"over {word}" if n - r >= 0.1 else word)
    return f"{max(1, round(hours))} hour{'s' if round(hours) != 1 else ''}"


def times(x: float) -> str:
    """Rounded down, so a claim is never bigger than the count: 1.26 -> '1¼', 2.9 -> '2¾', 12.8 -> '12'."""
    if x >= 10:
        return f"{int(x):,}"
    whole, q = int(x), int((x - int(x)) * 4)
    return f"{whole or ''}{['', '¼', '½', '¾'][q]}" or "0"


def code_match(lines: int) -> dict:
    """The biggest famous codebase, or pair of them, that the agents out-wrote; one alone wins if it is nearly as big."""
    big = CODEBASES[-1]
    if lines >= 2 * big[2]:
        return {"parts": [big], "lines": big[2], "multiple": lines / big[2]}
    cands = [[a] for a in CODEBASES] + [[a, b] for i, a in enumerate(CODEBASES) for b in CODEBASES[i + 1:]]
    fit = [(sum(p[2] for p in c), c) for c in cands if sum(p[2] for p in c) <= lines]
    if not fit:
        a = CODEBASES[0]
        return {"parts": [a], "lines": a[2], "fraction": lines / a[2]}
    best = max(t for t, _ in fit)
    singles = [(t, c) for t, c in fit if len(c) == 1 and t >= 0.9 * best]
    total, parts = max(singles or fit, key=lambda x: x[0])
    if len(parts) == 1 and lines >= 2 * total:
        return {"parts": parts, "lines": total, "multiple": lines / total}
    return {"parts": sorted(parts, key=lambda p: -p[2]), "lines": total}


def over(multiple: float) -> str:
    n = int(multiple)
    return {2: "twice over", 3: "three times over"}.get(n, f"{n} times over")


def code_sentence(m: dict) -> str:
    if "fraction" in m:
        return f"About {round(100 * m['fraction'])}% of the code in {m['parts'][0][0]}."
    if "multiple" in m:
        return f"More code than {m['parts'][0][0]}, {over(m['multiple'])}."
    names = [LONG_NAMES.get(p[0], p[0]) if len(m["parts"]) == 1 else p[0] for p in m["parts"]]
    return f"More code than {' and '.join(names)}{' combined' if len(names) > 1 else ''}."


def code_short(m: dict) -> str:
    if "fraction" in m:
        return f"{round(100 * m['fraction'])}% of MS-DOS"
    if "multiple" in m:
        return f"{int(m['multiple'])}× the code of {m['parts'][0][0]}"
    return "More code than " + " + ".join(p[0] for p in m["parts"])


def compare(st: dict) -> dict:
    """Every comparison that applies to this person; a card shows the ones it has room for."""
    w, out = {}, int(st["tokens"].get("output", 0))
    pace = st.get("pace") or {}
    models = st["models"]
    if out:
        mix = {m["name"]: m["output_tokens"] for m in models if m.get("output_tokens")} or {"": out}
        n = sum(mix.values()) or 1
        words = sum(out * c / n * words_per_token(m) for m, c in mix.items())
        hours = words / TYPING_WPM / 60
        w["typing"] = {"hours": round(hours), "years": round(hours / WORK_YEAR_H, 2), "span": span(hours), "source": "typing"}
        ratio = words / out
        cache_words = int(st["tokens"].get("cache_read", 0)) * ratio
        if cache_words >= 0.05 * WIKIPEDIA_WORDS:
            w["wikipedia"] = {"times": round(cache_words / WIKIPEDIA_WORDS, 2), "source": "wikipedia"}
    added = st["lines"]["added"]
    if added >= 1000:
        m = code_match(added)
        w["code"] = {"match": [{"name": p[0], "year": p[1], "lines": p[2]} for p in m["parts"]], "lines": m["lines"],
                     "sentence": code_sentence(m), "short": code_short(m), "source": "code",
                     **({"fraction": round(m["fraction"], 3)} if "fraction" in m else {}),
                     **({"multiple": round(m["multiple"], 1)} if "multiple" in m else {})}
    per_week = pace.get("lines_per_week") or 0
    if per_week >= 3 * CURSOR_WEEK_LINES[0]:
        team = per_week / CURSOR_WEEK_LINES[0]
        w["team"] = {"developers": int(team), "lines_per_week": round(per_week), "source": "cursor",
                     "top": top_label(top_share(per_week, *CURSOR_WEEK_LINES))}
    day_value = pace.get("claude_value_per_day") or 0
    if day_value > 0 and st["agents"] and st["agents"][0]["key"] == "claude-code":
        top = top_label(top_share(day_value, *CLAUDE_DAY_COST))
        if top:
            w["rank"] = {"top": top, "times_average": round(day_value / 13, 1), "source": "claude_cost"}
    at = st.get("agent_time") or {}
    if at.get("hours"):
        w["hours"] = {"hours": at["hours"], "span": span(at["hours"]), "source": None}
    if at.get("longest_claude_s", 0) >= TURN_P999_S:
        w["longest"] = {"seconds": at["longest_claude_s"], "source": "turns"}
    if at.get("median_claude_s", 0) >= 2 * TURN_MEDIAN_S:
        w["turn"] = {"times": round(at["median_claude_s"] / TURN_MEDIAN_S, 1), "seconds": at["median_claude_s"], "source": "turns"}
    w["manners"] = {"source": "altman"}
    return w


def duration(seconds: float) -> str:
    h, m, sec = int(seconds // 3600), int(seconds % 3600 // 60), int(seconds % 60)
    if h:
        return f"{h} h {m} min"
    return f"{m} min {sec} s" if m < 10 and sec else f"{m} min" if m else f"{sec} s"


def weeks_between(d0: str, d1: str) -> float:
    return max(7, (date.fromisoformat(d1) - date.fromisoformat(d0)).days + 1) / 7
