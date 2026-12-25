"""Estimate what the deleted conversations held, so that every card can cover the same months.

Claude Code deletes conversations after 30 days, and with them the hours, the lines and the little counts. Two things
outlive them: the time of every prompt and, in Claude Code's own statistics, the number of messages on each day. The
conversations still on disk say how much comes with one prompt, and those two say how much of it there was.

- Prompts alone put earlier months too high, because an agent does far more per prompt now than it did in spring.
  Messages alone put them too low. Their geometric mean lands in between: a prompt counts for the square root of how many
  messages it set off back then, against how many it does in the saved conversations.
- With no messages to go by, the prompt times still prove a minimum, since the gaps between them count as time too. The
  estimate is then the geometric mean of that minimum and the prompts alone.
- What was counted stays as it is. Only the missing part is estimated, from prompts and messages that are on record, and
  only when there is enough to learn from. Prompts that no log saw are not guessed at, so the result is on the low side.

Nothing here reads or keeps a prompt: it works on times and counts.
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import date

from .engine.pp_common import runs
from .engine.pp_edits import is_edit
from .stats import agent_intervals, collect, local_day, marks, prompts_of, union_minutes

# Fewer saved prompts or days than this say too little about how someone works.
MIN_PROMPTS, MIN_DAYS = 20, 3
# The messages per prompt are averaged over this many prompts around a day.
NEARBY_PROMPTS = 40
# A missing prompt counts for no less than a quarter, and no more than twice, of one in the saved conversations.
LEAST, MOST = 0.25, 2.0
DAY_LIMIT = 16 * 60  # minutes on one day
SAME_PROMPT_S = 5  # one prompt can be in two logs, a moment apart
MARKS = ("please", "thanks", "it_works", "questions", "shouts")
WORK = ("clears", "plan_mode", "compactions", "absolutely_right")
REDIRECTS = ("interrupts", "rejections", "corrections")


def _between(x: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, x))


def _by_day(times) -> dict[date, list[float]]:
    out: dict[date, list[float]] = {}
    for t in sorted(times):
        out.setdefault(local_day(t), []).append(t)
    return out


def missing_prompts(logged: list[float], saved: list[float], before: date) -> dict[date, list[float]]:
    """The prompts from before `before` whose conversation is gone, by day: as many as the log holds beyond the saved ones."""
    kept, out = _by_day(saved), {}
    for d, times in _by_day(logged).items():
        there = kept.get(d, [])
        if d < before and len(times) > len(there):
            gone = [t for t in times if not any(abs(t - s) <= SAME_PROMPT_S for s in there)]
            out[d] = gone[:len(times) - len(there)]
    return {d: times for d, times in out.items() if times}


def _rates(sessions: list[dict], labels: dict) -> dict | None:
    """What comes with one prompt in these conversations, or None when there are too few of them."""
    prompts = [ev for s in sessions for ev in prompts_of(s)]
    if len(prompts) < MIN_PROMPTS or len({local_day(ev["t"]) for ev in prompts}) < MIN_DAYS:
        return None
    c = collect(sessions, labels)
    tokens = sum(int(n or 0) for s in sessions for part in (s.get("replies"), s.get("subagent_replies"))
                 for n in ((part or {}).get("tokens") or {}).values())
    each = {"minutes": c["sessions"]["active_minutes"], "subagents": c["sessions"]["subagents"], "lines_added": c["code"]["lines_added"],
            "lines_removed": c["code"]["lines_removed"],
            "files_touched": c["code"]["files_touched"], "words_typed": c["code"]["words_typed"], "output_tokens": c["tokens"]["output"] or 0, "tokens": tokens,
            **{k: c["redirects"][k] for k in REDIRECTS}, **{k: c["fun"][k] for k in MARKS + WORK}}
    return {**{k: v / len(prompts) for k, v in each.items()},
            "openers": {word: n / len(prompts) for word, n in _openers(sessions).items()}}


def _openers(sessions: list[dict]) -> Counter:
    words = (marks(ev.get("text"))[1] for s in sessions for ev in prompts_of(s) if ev.get("via") in ("prompt", "queued"))
    return Counter(word for word in words if word)


def _missing_work(missing: dict[date, list[float]], got: dict, minutes: float, w: dict) -> dict[date, tuple[float, float]]:
    """{day: (work, messages)} for the conversations that are gone, both as a number of prompts of the saved kind."""
    saved = Counter(local_day(ev["t"]) for s in got["whole"] for ev in prompts_of(s))
    ours, whole_days = got.get("messages") or Counter(), got.get("whole_days") or {}
    seen = [(d, n, ours[d]) for d, n in saved.items() if ours[d]]
    usual = sum(m for _, _, m in seen) / sum(n for _, n, _ in seen) if seen else 0
    seen += [(d, len(times), whole_days[d] - ours[d]) for d, times in missing.items() if whole_days.get(d, 0) > ours[d]]
    # Days on which only the statistics saw Claude Code: there are no prompts to weigh, so their messages stand alone.
    out = {d: (whole_days[d] / usual,) * 2 for d in got.get("other_days", ()) if d in whole_days and usual}
    if usual and sum(n for d, n, _ in seen if d < w["recent_from"]) >= MIN_PROMPTS:
        for day, times in missing.items():
            prompts = messages = 0
            for _, n, m in sorted(seen, key=lambda x: (abs((x[0] - day).days), x[0])):
                prompts, messages = prompts + n, messages + m
                if prompts >= NEARBY_PROMPTS:
                    break
            weight = _between(math.sqrt(messages / prompts / usual), LEAST, MOST)
            out[day] = len(times) * weight, len(times) * weight ** 2
        return out
    proven = sum(b - a for times in missing.values() for a, b in runs(times)) / 60
    prompts_alone = minutes * sum(len(times) for times in missing.values())
    weight = _between(math.sqrt(proven / prompts_alone), LEAST, 1.0) if prompts_alone else 1.0
    return {**out, **{day: (len(times) * weight, len(times) * weight ** 2) for day, times in missing.items()}}


def _new_files(sessions: list[dict], files: int, linear: float) -> float:
    """`linear` more files at the usual rate, less those edited before: the same files come back more in some projects."""
    days: dict[date, set[str]] = {}
    for s in sessions:
        for ev in s["events"]:
            if is_edit(ev) and ev.get("t"):
                days.setdefault(local_day(ev["t"]), set()).update(f.replace("\\", "/").lower() for f in ev.get("files") or [ev.get("file")] if f)
    order, half = sorted(days), len(days) // 2
    if not files or not half:
        return linear
    apart = sum(len(set().union(*(days[d] for d in part))) for part in (order[:half], order[half:]))
    growth = _between(1 + math.log2(files / apart), 0.5, 1.0) if apart else 1.0
    return files * ((files + linear) / files) ** growth - files


def about(total: int, counted: int, part: int | None = None) -> int:
    """An estimated total, rounded to what its estimated part can carry: a third of that part, down to a power of ten.
    Numbers that are added up on a card share the `part` of their sum. The server rounds the same way, so the page says
    what the preview said."""
    step = 10 ** (len(str((part or total - counted) // 3)) - 1)
    return max(counted, (total + step // 2) // step * step)


def estimate(agents: dict, labels: dict, counts: dict, activity: dict | None, w: dict) -> dict | None:
    """The year's counts with the missing part filled in, over the days of `activity`. None when nothing is missing, or when
    nothing can be said about it. `counts` holds what was counted from the conversations on disk."""
    if not activity:
        return None
    sessions = [s for got in agents.values() for s in got["whole"]]
    everyone = _rates(sessions, labels)
    minutes: Counter = Counter()
    more: Counter = Counter()
    openers = _openers(sessions)
    gaps: list[tuple[float, float]] = []
    filled, counted = False, True
    for got in agents.values():
        if not (got.get("conversations") or {}).get("partial"):
            continue
        missing = missing_prompts(got["year_times"], [ev["t"] for s in got["whole"] for ev in prompts_of(s)], w["recent_from"])
        rate = _rates(got["whole"], labels) or everyone
        gone = _missing_work(missing, got, rate["minutes"], w) if rate else {}
        if not gone:
            continue
        filled, noted = True, got.get("marks")
        saved_tokens = (got.get("tokens") or {}).get("days", set()) & set(got.get("whole_days") or {})
        for day, (work, messages) in gone.items():
            minutes[day] += work * rate["minutes"]
            for k in ("subagents", "lines_added", "lines_removed", "files_touched", *REDIRECTS, *WORK):
                more[k] += work * rate[k]
            more["output_tokens"] += messages * rate["output_tokens"]
            if day not in saved_tokens:
                more["tokens"] += messages * rate["tokens"]
        for times in missing.values():
            gaps += runs(times)
            if noted is None:
                counted = False
                for k in (*MARKS, "words_typed"):
                    more[k] += len(times) * rate[k]
                openers.update({word: len(times) * n for word, n in rate["openers"].items()})
                continue
            for names, word, words in (noted.get(t, ((), None, 0)) for t in times):
                more.update(names)
                more["words_typed"] += words
                openers.update([word] if word else [])
    if not filled:
        return None
    counted_on: dict[date, list[tuple[float, float]]] = {}
    for a, b in agent_intervals(sessions):
        counted_on.setdefault(local_day(a), []).append((a, b))
    fits = sum(min(n, max(0, DAY_LIMIT - union_minutes(counted_on.get(day, [])))) for day, n in minutes.items())
    code, fun, used = counts["code"], counts["fun"], sum((b["usage"] or {}).get("total", 0) for b in counts["agents"])
    top = max(openers.items(), key=lambda kv: (kv[1], kv[0]), default=None)
    return {
        "from": activity["from"], "to": activity["to"], "prompts": activity["prompts"],
        "saved_prompts": sum(len(prompts_of(s)) for s in sessions),
        "active_minutes": counts["sessions"]["active_minutes"] + round(max(fits, union_minutes(gaps))),
        "subagents": counts["sessions"]["subagents"] + round(more["subagents"]),
        "lines_added": code["lines_added"] + round(more["lines_added"]),
        "lines_removed": code["lines_removed"] + round(more["lines_removed"]),
        "files_touched": code["files_touched"] + round(_new_files(sessions, code["files_touched"], more["files_touched"])),
        "words_typed": code["words_typed"] + round(more["words_typed"]),
        "output_tokens": (counts["tokens"]["output"] or 0) + round(more["output_tokens"]),
        "tokens": used + round(more["tokens"]),
        "redirects": {k: counts["redirects"][k] + round(more[k]) for k in REDIRECTS},
        "fun": {**{k: fun[k] + round(more[k]) for k in MARKS + WORK},
                "opener": {"word": top[0], "count": round(top[1])} if top and top[1] >= 3 else None},
        # whether the words, the pleases, the questions and the like are real counts, from the prompt log, instead of estimates
        "counted": counted,
    }
