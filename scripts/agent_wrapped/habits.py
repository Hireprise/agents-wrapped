"""The habit in front of the type, as in "The Impatient Orchestrator": the number furthest from a typical developer's.

contract/types.json has the labels and card lines, for the server and the page to share, and two numbers for each habit: a
`typical` one, which scores 0, and a `strong` one, which scores 1, so that hours, shares and counts can be compared. The
highest score wins. When none is high enough the title has the hour with the most prompts, "The 4 PM Orchestrator", so
nobody is left with the type alone. The rules are the server's (its habits.py): change both.
"""
from __future__ import annotations

import math

from .allowlists import TYPES
from .estimate import about
from .stats import EARLY_HOURS, NIGHT_HOURS, PASTES_MARKED

HABITS = TYPES["habits"]
LUNCH_HOURS = (12, 13)
# The agents whose logs say when the person pressed stop, when they cleared the chat, and what they typed while the agent
# was busy. From any other agent a zero means "not recorded", so its prompts and sessions stay out of those shares.
STOPS_RECORDED = {"claude-code", "codex", "opencode", "gemini-cli"}
CLEARS_RECORDED = {"claude-code"}
WAITING_RECORDED = {"claude-code"}
# The habit of whoever has no other, since everyone who prompts has a busiest hour, and the one that needs no number at all.
BUSIEST_HOUR, LAST_RESORT = "power_hour", "one_of_a_kind"
# What a number that is missing or makes no sense raises in the sums below.
UNREADABLE = (ArithmeticError, AttributeError, LookupError, TypeError, ValueError)
# The lowest score that makes a habit.
ENOUGH = 0.75


def _share(part, whole, least: int) -> float | None:
    """part / whole, or None when it isn't recorded or there is too little to go on."""
    return part / whole if part is not None and whole and whole >= least else None


def _recent(p: dict, key: str, agents: set[str] | None = None) -> int:
    return sum(a["recent"][key] for a in p["agents"] if agents is None or a["agent"] in agents)


def _length(minutes: int) -> str:
    """As the server prints it."""
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60}h" + (f" {minutes % 60}m" if minutes % 60 else "")


def _pct(share: float) -> str:
    """Whole percents, except near the ends, where a whole number would overstate: as the server prints them."""
    value = share * 100
    if share >= 1:
        return "100%"
    if value > 99:
        return f"{min(value, 99.9):.1f}%"
    return "<1%" if 0 < value < 1 else f"{value:.0f}%"


def _busiest_hour(p: dict) -> str:
    hours = p["clock"]["hours"]
    h = hours.index(max(hours))
    return f"{h % 12 or 12} {'AM' if h < 12 else 'PM'}"


def _busiest_day(p: dict) -> tuple[float | None, int]:
    """The busiest day against the average active one, and its prompts, from the same block as the `day` card. Days that are
    only known to have had prompts can't be in the average, so without the count of each day it is that of `streaks`."""
    known, streaks = p.get("activity") or {}, p["streaks"]
    counted = [n for n in known.get("daily") or () if n]
    most = ((known or streaks).get("busiest_day") or {}).get("prompts") or 0
    if counted:
        top, days, total = max(counted), len(counted), sum(counted)
    else:
        top, days, total = (streaks.get("busiest_day") or {}).get("prompts") or 0, streaks["active_days"], sum(p["clock"]["hours"])
    return top * days / total if top and total >= 200 and days >= 10 else None, most


def _own_words(p: dict, prompts: int) -> tuple[bool, float | None]:
    """Whether the counts that are read from the prompts' text are the person's own, and the words in one of their prompts.
    A build with `own_prompts` left out what may be pasted; without it, only Claude Code's prompts can be trusted."""
    quirks = p.get("quirks") or {}
    own = quirks.get("own_prompts")
    if own is None:
        mostly = _recent(p, "prompts", PASTES_MARKED) >= 0.8 * prompts
        return mostly, _share(p["code"]["words_typed"] or None, prompts, 100) if mostly else None
    return True, _share(quirks.get("own_words") or None, own, 100) if own * 2 >= prompts else None


def measure(p: dict) -> dict[str, tuple]:
    """{habit: (the number that is scored, the number to show)}. The first is None when there is too little to tell."""
    hours, days, fun, code, prompts = p["clock"]["hours"], p["clock"]["weekdays"], p["fun"], p["code"], _recent(p, "prompts")
    longest, polite, quirks = p["sessions"]["longest_minutes"], fun["please"] + fun["thanks"], p.get("quirks") or {}
    stops, refused, corrected = (p["redirects"][k] for k in ("interrupts", "rejections", "corrections"))
    # an upload's `activity` also holds the days of logs that miss part of the year
    streak = max(p["streaks"]["longest"], (p.get("activity") or {}).get("longest_streak") or 0)
    words = _share(code["words_typed"] or None, prompts, 100)
    typed, own = _own_words(p, prompts)
    # pasted text only ever adds words, so whoever is brief with it is brief without
    words = words if own is None else own
    pace = None if words is None else f"{words:.0f}" if words >= 2 else f"{words:.1f}"
    if quirks.get("sitting_minutes") is not None:
        longest = quirks["sitting_minutes"]
    # one chat in each folder is how some apps file their chats, not someone going back and forth between projects
    projects = fun["projects"] if prompts >= 100 and _recent(p, "sessions") >= 2 * fun["projects"] else None
    # scored over the prompts that can tell, shown over them all: the line says "of messages", and then never says too much
    claude = _recent(p, "prompts", WAITING_RECORDED)
    curt = not fun["thanks"] and fun["please"] < 0.02 * prompts and words is not None and words <= HABITS["terse"]["typical"]
    reply = quirks.get("reply_seconds")
    reply = None if reply is None else max(reply, 2)  # "within 1 seconds" isn't English
    opener = fun["opener"] or {}
    # an hour counts once it has a quarter of an even share, or a long year would fill the clock with stray prompts, and
    # ten prompts, or a short one would
    regular = sum(1 for n in hours if n >= 10 and n * 100 >= sum(hours))
    all_stops_recorded = all(a["agent"] in STOPS_RECORDED for a in p["agents"] if a["recent"]["prompts"])
    stopped = _share(stops + refused, prompts, 300) if all_stops_recorded else None

    def of(some, whole, least: int) -> tuple:
        share = _share(some, whole, least)
        return share, _pct(share or 0)

    def in_text(count: int) -> float | None:
        return _share(count, prompts, 100) if typed else None

    def starts_with(word: str) -> tuple:
        count = opener["count"] if opener.get("word") == word else None
        return _share(count, prompts, 100), count

    # terse needs the quirks: skills from before them counted a sentence without spaces, as in Chinese, as one word
    return {
        "night_owl": of(sum(hours[h] for h in NIGHT_HOURS), sum(hours), 200),
        "early_bird": of(sum(hours[h] for h in EARLY_HOURS), sum(hours), 200),
        "lunch_break": of(sum(hours[h] for h in LUNCH_HOURS), sum(hours), 200),
        "weekend": of(days[5] + days[6], sum(hours), 200),
        "polite": (in_text(polite), polite),
        "ruthless": (prompts if prompts >= 500 and curt else None, prompts),
        "shouty": (in_text(fun["shouts"]), fun["shouts"]),
        "impatient": (_share(quirks.get("waiting"), claude, 100) if claude * 2 >= prompts else None, _pct((quirks.get("waiting") or 0) / max(prompts, 1))),
        "trigger_happy": (_share(stops, _recent(p, "prompts", STOPS_RECORDED), 100), stops),
        "marathon": (longest if prompts >= 100 else None, _length(longest or 0)),
        "curious": (in_text(fun["questions"]), fun["questions"]),
        "terse": (words if quirks else None, pace),
        "novelist": (own, pace),
        "fresh_start": (_share(fun["clears"], _recent(p, "sessions", CLEARS_RECORDED), 20), fun["clears"]),
        "unbroken": (streak or None, streak),
        "juggling": (projects, fun["projects"]),
        "binge": _busiest_day(p),
        "round_the_clock": (regular if sum(hours) >= 200 else None, regular),
        "hard_to_please": (in_text(refused + corrected), refused + corrected),
        "easy_going": (stopped, _pct(1 - min(stopped or 0, 1))),
        "tidy": (_share(code["lines_removed"], code["lines_added"], 1000), code["lines_removed"]),
        "lets_go": starts_with("lets"),
        "fix_it": starts_with("fix"),
        "lowercase": of(quirks.get("lowercase"), prompts, 100),
        "dot_dot_dot": of(quirks.get("trailing_dots") if typed else None, prompts, 100),
        "channel_surfing": of(quirks.get("chat_switches"), prompts, 100),
        "tab_hoarding": of(quirks.get("resumed_chats"), _recent(p, "sessions"), 20),
        "quick_draw": (reply if quirks.get("replies", 0) >= 50 else None, reply),
        "one_more_thing": of(quirks.get("one_more"), prompts, 100),
        "midnight": of(quirks.get("late_pushes"), quirks.get("pushes"), 20),
    }


def _over_the_year(p: dict) -> dict[str, str | None]:
    """The numbers to show once the page fills in the missing months, by the server's rules. A habit is still picked on
    the last 30 days, so its line goes when the year says otherwise."""
    e = p.get("estimates")
    if not e:
        return {}
    # the year only has the longest session, which counts the agent's work while nobody was there
    sitting = (p.get("quirks") or {}).get("sitting_minutes") is not None
    counts, f, plus = p["totals"] or p, e["fun"], p["activity"]["at_least"]

    def logged(n: int, counted: int) -> str:
        if e["counted"] or n <= counted:
            return f"{n:,}{'+' if plus and e['counted'] and n >= 10 else ''}"
        return f"~{about(n, counted):,}"

    def guessed(n: int, counted: int, part: int | None = None) -> str:
        return f"~{about(n, counted, part):,}" if n > counted else f"{n:,}"

    was, turned = counts["fun"], counts["redirects"]
    extra = sum(e["redirects"].values()) - sum(turned.values())
    back = [(about(n, turned[k], extra) if n > turned[k] else n, n > turned[k]) for k, n in e["redirects"].items() if k != "interrupts"]
    first = f["opener"] or {}
    same = was["opener"]["count"] if was["opener"] and was["opener"]["word"] == first.get("word") else 0
    polite = f["please"] + f["thanks"]
    if not e["counted"]:
        polite = about(f["please"], was["please"]) + about(f["thanks"], was["thanks"])
    return {
        "polite": f"~{polite:,}" if not e["counted"] and polite > was["please"] + was["thanks"] else logged(polite, polite),
        "shouty": logged(f["shouts"], was["shouts"]), "curious": logged(f["questions"], was["questions"]),
        "fresh_start": guessed(f["clears"], was["clears"]),
        "trigger_happy": guessed(e["redirects"]["interrupts"], turned["interrupts"], extra),
        "ruthless": None if f["thanks"] else f"{e['prompts']:,}{'+' if plus else ''}",
        **({} if sitting else {"marathon": _length(counts["sessions"]["longest_minutes"])}),
        "hard_to_please": f"{'~' if any(more for _, more in back) else ''}{sum(n for n, _ in back):,}",
        "tidy": guessed(e["lines_removed"], counts["code"]["lines_removed"]),
        **{key: logged(first["count"], same) if first.get("word") == word else None for key, word in (("lets_go", "lets"), ("fix_it", "fix"))},
    }


def _score(habit: dict, value: float) -> float:
    """0 for a typical number and 1 for a strong one: shares on the scale of odds, other numbers on that of ratios."""
    def scale(x: float) -> float:
        if not habit.get("share"):
            return math.log(max(x, 0.1))
        x = min(max(x, 0.005), 0.97)
        return math.log(x / (1 - x))

    typical = scale(habit["typical"])
    return (scale(value) - typical) / (scale(habit["strong"]) - typical)


def pick(p: dict) -> str:
    """The strongest habit of those that fit the type, or the busiest hour when none is strong enough."""
    try:
        scores = {key: _score(HABITS[key], value) for key, (value, _) in measure(p).items()
                  if value is not None and p["type"]["primary"] not in HABITS[key].get("not_for", ())}
    except UNREADABLE:
        scores = {}
    scores = {key: score for key, score in scores.items() if score >= ENOUGH}
    if not scores:
        return BUSIEST_HOUR if any((p.get("clock") or {}).get("hours") or ()) else LAST_RESORT
    return max(scores, key=scores.get)


def _line(p: dict, key: str) -> str | None:
    if key == LAST_RESORT:
        return None
    shown = _busiest_hour(p) if key == BUSIEST_HOUR else measure(p)[key][1]
    try:
        shown = _over_the_year(p).get(key, shown)
    except UNREADABLE:
        return None  # the year's numbers can't be read, and the last 30 days' would be passed off as them
    return HABITS[key]["line"].replace("{n}", f"{shown:,}" if isinstance(shown, int) else shown) if shown is not None else None


def title(p: dict) -> dict:
    """The title and the line under it, which can be missing. The title never is."""
    key = pick(p)
    label = _busiest_hour(p) if key == BUSIEST_HOUR else HABITS[key]["label"]
    return {"title": f"The {label} {TYPES['types'][p['type']['primary']]['short']}", "title_line": _line(p, key)}
