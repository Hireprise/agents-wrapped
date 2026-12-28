"""Count the facts on the cards from the readers' events. Every number here is counted, never written by a model."""
from __future__ import annotations

import os
import re
import statistics
from collections import Counter
from datetime import date, datetime, timedelta

from .allowlists import (ALLOW, NOT_PROGRAMMING, command_of, language_of, model_slug, opener, own_text, tool_kind,
                         word_count, words_in)
from .engine.pp_common import LINK_RX, PARALLEL_TOOLS, SHELL_TOOLS, runs
from .engine.pp_edits import is_edit
from .manners import PLEASE_RX, THANKS_RX

PROMPT_VIAS = {"prompt", "queued", "command"}
SURFACES = list(ALLOW["surfaces"])
IT_WORKS_RX = re.compile(r"(?<!n't )(?<!not )\b(it|that|this|everything|now it)\s+(works|worked|is working)\b|\bworks now\b|\bit'?s working\b", re.I)
ONE_MORE_RX = re.compile(r"\W*(?:and )?(?:also|one more|one last|another thing|last thing)\b", re.I)
ACTIVE_GAP_S = 30 * 60
# A chat left for this long, and over midnight, is one that was picked up again on another day.
RESUMED_GAP_S = 4 * 3600
# Someone who hasn't written for this long isn't sitting there, though their agent may be hard at work.
SITTING_GAP_S = 3600
# The agents whose logs mark what was pasted. In any other's, a prompt this long may be a log or a brief from elsewhere: it is
# the length from which Codex folds a paste away in its own prompt box.
PASTES_MARKED = {"claude-code"}
MAY_BE_PASTED = 1000


def local_day(t: float) -> date:
    return datetime.fromtimestamp(t).date()


def prompts_of(session: dict) -> list[dict]:
    return [ev for ev in session["events"] if ev.get("k") == "human" and ev.get("via") in PROMPT_VIAS]


def own_prompts(session: dict) -> list[dict]:
    """The prompts whose text is the person's own, as far as the log can tell."""
    return [ev for ev in prompts_of(session) if session.get("tool") in PASTES_MARKED or len(own_text(ev.get("text"))) <= MAY_BE_PASTED]


def project_of(cwd: str) -> str:
    """The project a chat's folder belongs to: the git repository around it, so its worktrees and the folders in it are one
    project. The folder itself when there is none, or when it is gone or on another machine. It is only compared here."""
    folder = re.sub(r"/\.claude/worktrees/.*", "", str(cwd).replace("\\", "/")).rstrip("/")
    home, d = os.path.expanduser("~").replace("\\", "/").rstrip("/").lower(), folder
    try:
        while "/" in d and not d.startswith("//") and (d == folder or d.lower() != home):  # a home folder kept in git is no project
            git = d + "/.git"
            if os.path.isdir(git):
                return d.lower()
            if os.path.isfile(git):
                with open(git, encoding="utf-8", errors="replace") as fh:
                    of = re.match(r"gitdir: *(.+)/\.git/worktrees/", fh.read(2000).replace("\\", "/"))
                return (of.group(1) if of else d).lower()
            d = d.rsplit("/", 1)[0]
    except (OSError, ValueError):
        pass
    return folder.lower()


def surface(session: dict) -> str:
    e = str(session.get("entrypoint") or "").lower()
    tool = session.get("tool")
    if tool == "cursor":
        return "ide"
    if tool in ("gemini-cli", "antigravity", "opencode"):
        return "terminal"
    if "vscode" in e:
        return "vscode"
    if "jetbrains" in e or "intellij" in e:
        return "jetbrains"
    if "desktop" in e:
        return "desktop"
    if e in ("cli", "codex_cli_rs", "codex-tui", "codex_cli", "") or "cli" in e or "tui" in e:
        return "terminal"
    if "web" in e or "remote" in e:
        return "web"
    return "other"


def longest_streak(days: set[date]) -> int:
    best = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev and d - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = d
    return best


def active_minutes(times: list[float]) -> float:
    """Time spent in a session, counting only gaps of up to 30 minutes, so a window left open overnight doesn't count."""
    ts = sorted(times)
    return sum(b - a for a, b in zip(ts, ts[1:]) if b - a <= ACTIVE_GAP_S) / 60


def longest_stretch(times: list[float]) -> float:
    """The longest sitting in a session, in minutes: a chat picked up again days later is not one long session."""
    return max((b - a for a, b in runs(times, ACTIVE_GAP_S)), default=0) / 60


def longest_sitting(session: dict) -> float:
    """The longest stretch of work in a session, in minutes, that the person was there for."""
    asked = [ev["t"] for ev in prompts_of(session) if ev.get("t")]
    worked = runs([ev["t"] for ev in session["events"] if ev.get("t") and not ev.get("sub")], ACTIVE_GAP_S)
    return max((b - a for start, end in worked for a, b in runs([t for t in asked if start <= t <= end], SITTING_GAP_S)), default=0) / 60


def union_minutes(intervals: list[tuple[float, float]]) -> int:
    """Time with at least one agent at work: overlapping sessions and subagents count once."""
    total, end = 0.0, None
    for a, b in sorted(intervals):
        if end is None or a > end:
            total += b - a
            end = b
        elif b > end:
            total += b - end
            end = b
    return round(total / 60)


def is_shout(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 8 and len(text.split()) >= 2 and sum(c.isupper() for c in letters) / len(letters) >= 0.8


def marks(text: str | None) -> tuple[list[str], str | None, int]:
    """What a prompt adds to the counts: the names of the little ones it counts for, its first word if that is on the list,
    and how many words it has."""
    own = own_text(text)
    found = [("please", PLEASE_RX.search(own)), ("thanks", THANKS_RX.search(own)), ("it_works", IT_WORKS_RX.search(own)),
             ("questions", any(mark in LINK_RX.sub(" ", own) for mark in "?\uff1f\u061f")), ("shouts", is_shout(own))]
    return [name for name, hit in found if hit], opener(text), words_in(own)


def no_capitals(text: str) -> bool:
    """Eight or more letters that have a capital, and not one that is: a script without capitals is not lowercase. Georgian
    has them in Unicode but not in writing."""
    letters = [c for c in text if c.lower() != c.upper() and not "\u10d0" <= c <= "\u10ff"]
    return len(letters) >= 8 and not any(c.isupper() for c in letters)


def picked_up_again(session: dict) -> bool:
    """Whether they came back to this chat on another day. An evening that runs past midnight is still one sitting."""
    times = sorted(ev["t"] for ev in prompts_of(session) if ev.get("t"))
    return any(b - a >= RESUMED_GAP_S and local_day(a) != local_day(b) for a, b in zip(times, times[1:]))


def quirks(sessions: list[dict]) -> dict | None:
    """How they prompt, for the habit in the title. None if the logs hold something these counts can't read: a page can do
    without them, and must not fail on them."""
    try:
        asked = sorted(((ev["t"], n, ev) for n, s in enumerate(sessions) for ev in prompts_of(s) if ev.get("t")), key=lambda x: x[:2])
        own = [own_text(ev.get("text")) for s in sessions for ev in own_prompts(s) if ev.get("t") and ev.get("via") in ("prompt", "queued")]
        marked = [ev for s in sessions if s.get("tool") in PASTES_MARKED for ev in prompts_of(s)]
        # a message that waited, or slipped in mid-task, answers nothing the agent had just said
        waited = sum(1 for _, _, ev in asked if ev["via"] == "queued" or ev.get("waited"))
        replies = [ev["since_agent"] for _, _, ev in asked if ev["via"] == "prompt" and not ev.get("waited") and (ev.get("since_agent") or 0) > 0]
        half = statistics.median(replies) if replies else None
        pushed = [datetime.fromtimestamp(ev["t"]).hour for s in sessions for ev in s["events"] if ev.get("k") == "tool" and not ev.get("sub") and ev.get("t")
                  and not ev.get("err") and not ev.get("rejected") and ev.get("push")]
        return {"waiting": waited, "lowercase": sum(map(no_capitals, own)), "trailing_dots": sum(1 for t in own if t.endswith(("..", "\u2026", "\u3002\u3002"))),
                "chat_switches": sum(1 for a, b in zip(asked, asked[1:]) if a[1] != b[1]), "resumed_chats": sum(map(picked_up_again, sessions)),
                "one_more": sum(1 for t in own if ONE_MORE_RX.match(t)), "replies": len(replies),
                "reply_seconds": round(half) if half is not None and half <= ACTIVE_GAP_S else None,
                "pushes": len(pushed), "late_pushes": sum(1 for h in pushed if h in NIGHT_HOURS),
                "own_prompts": len(marked), "own_words": sum(word_count(ev.get("text")) for ev in marked),
                "sitting_minutes": int(max(map(longest_sitting, sessions), default=0))}
    except (ArithmeticError, AttributeError, LookupError, OSError, TypeError, ValueError):
        return None


def agent_intervals(sessions: list[dict]) -> list[tuple[float, float]]:
    """When each agent was at work: the stretches of every session with a prompt, the person's or another agent's, and every
    subagent's run."""
    out = []
    for s in sessions:
        ts = [ev["t"] for ev in s["events"] if ev.get("t") and not ev.get("sub")]
        if ts and (prompts_of(s) or s.get("by_agent")):
            out += runs(ts)
        out += s.get("subagent_spans") or []
    return out


def max_overlap(intervals: list[tuple[float, float]]) -> int:
    marks = sorted([(a, 1) for a, _ in intervals] + [(b, -1) for _, b in intervals], key=lambda x: (x[0], x[1]))
    cur = best = 0
    for _, d in marks:
        cur += d
        best = max(best, cur)
    return best


def runs_a_team(sessions: list[dict]) -> bool:
    """Whether they hand work to subagents often (10 or more) and have had 3 or more agents working at once."""
    started = sum(1 for s in sessions for ev in s["events"]
                  if ev.get("k") == "tool" and ev.get("name") in PARALLEL_TOOLS and not ev.get("rejected"))
    return started >= 10 and max_overlap(agent_intervals(sessions)) >= 3


def top(counter: Counter, n: int, key: str, val: str, other: bool = True) -> list[dict]:
    """The n largest entries; the rest fold into `other` so totals still add up."""
    items = [(k, v) for k, v in counter.most_common() if v > 0 and k != "other"]
    head = items[:n]
    rest = sum(v for _, v in items[n:]) + counter.get("other", 0)
    out = [{key: k, val: v} for k, v in head]
    if other and rest:
        out.append({key: "other", val: rest})
    return out


def year_times(agents: dict, w: dict) -> tuple[dict[str, list[float]], bool]:
    """Each agent's prompt times for the year cards, and whether those cards reach back past the last 30 days.

    An agent whose log misses part of the year counts for the last 30 days only, and the others still count in full:
    one incomplete log never hides another agent's months.
    """
    recent = {a: [ev["t"] for s in got["sessions"] for ev in prompts_of(s) if ev.get("t")] for a, got in agents.items()}
    partial = {a for a, got in agents.items() if got.get("year_partial")}
    complete = {a: got["year_times"] for a, got in agents.items() if a not in partial}
    # In January the last 30 days hold more than the new year does, so they are the year.
    young = w["year_start"] > w["recent_cutoff"]
    # Cards over the year need something from it, and next to a partial log it has to be from before the 30 days.
    since = w["recent_cutoff"] if partial else float("inf")
    if young or not any(t < since for times in complete.values() for t in times):
        return recent, False
    return {a: complete.get(a, recent[a]) for a in agents}, True


def coverage(got: dict, w: dict) -> dict | None:
    """The days an agent is known to have been used, first to last, or None without any. For an incomplete log it holds
    at least the whole last 30, even without a prompt in them, since earlier ones are still missing."""
    days = {local_day(t) for t in got["year_times"]} | got.get("other_days", set())
    if got.get("year_partial"):
        days |= {w["recent_from"], w["end_day"]}
    if not days:
        return None
    return {"from": min(days).isoformat(), "to": max(days).isoformat(), "partial": bool(got.get("year_partial"))}


def activity(agents: dict, w: dict) -> dict | None:
    """Every day of the year with a prompt in any log, those that miss part of the year included, so its numbers are a
    minimum when `at_least` is set. None in January, when the last 30 days are the year."""
    if w["year_start"] > w["recent_cutoff"]:
        return None
    times = sorted(t for got in agents.values() for t in got["year_times"])
    days = {local_day(t) for t in times}.union(*(got.get("other_days", set()) for got in agents.values()))
    if not times:
        return None
    per_day = Counter(local_day(t) for t in times)
    first, busiest = datetime.fromtimestamp(times[0]), max(per_day.items(), key=lambda kv: (kv[1], kv[0]))
    by_month = Counter(d.month for d in days)
    span = [min(days) + timedelta(days=n) for n in range((max(days) - min(days)).days + 1)]
    return {"from": min(days).isoformat(), "to": max(days).isoformat(), "prompts": len(times), "active_days": len(days),
            # A day that only Claude Code's statistics know of has no count: null, never a zero.
            "daily": [per_day[d] or (None if d in days else 0) for d in span],
            "longest_streak": longest_streak(days),
            "months": [by_month[m] if min(days).month <= m <= w["end_day"].month else None for m in range(1, 13)],
            "busiest_day": {"date": busiest[0].isoformat(), "prompts": busiest[1]},
            "first_prompt": {"date": first.date().isoformat(), "minute": first.hour * 60 + first.minute},
            "at_least": any(got.get("year_partial") or got.get("incomplete") for got in agents.values())}


def token_use(got: dict) -> dict | None:
    """Every token an agent used this year, by model: Claude Code's from its own statistics too, the others' from their
    conversations, where a chat that switched models counts under `other`."""
    if "tokens" in got:
        t = got["tokens"]
        if not t:
            return None
        models, start, end, saved = Counter(), t["from"], t["to"], t["saved"]
        for m, n in t["models"].items():
            models[model_slug(m)] += n
    else:
        models, saved = Counter(), False
        for s in got["whole"] or got["sessions"]:
            for part in (s.get("replies"), s.get("subagent_replies")):
                used, n = (part or {}).get("models") or {}, sum(((part or {}).get("tokens") or {}).values())
                models[model_slug(next(iter(used))) if len(used) == 1 else "other"] += int(n)
        times = [ev["t"] for s in got["whole"] or got["sessions"] for ev in prompts_of(s)]
        if not times or not sum(models.values()):
            return None
        start, end = local_day(min(times)), local_day(max(times))
    return {"from": start.isoformat(), "to": end.isoformat(), "total": sum(models.values()),
            "models": top(models, 7, "model", "tokens"), "source": "stats" if saved else "logs"}


def totals(sessions: list[dict], labels: dict, agents: dict, w: dict) -> dict | None:
    """The same counts as `collect`, over every conversation since 1 January that is still on disk; None when none is
    older than the last 30 days. `at_least` says that some agent had more of them."""
    times = [ev["t"] for s in sessions for ev in prompts_of(s)]
    if not times or min(times) >= w["recent_cutoff"]:
        return None
    c = collect(sessions, labels)
    return {"from": local_day(min(times)).isoformat(), "to": w["end_day"].isoformat(),
            "at_least": any((got.get("conversations") or {}).get("partial") for got in agents.values()),
            "prompts": len(times), "active_days": len({local_day(t) for t in times}),
            **{k: c[k] for k in ("models", "tokens", "code", "sessions", "languages", "toolbelt", "redirects", "fun")}}


def agent_block(agent: str, got: dict, w: dict) -> dict:
    sessions, y = got["sessions"], got["year"] or {}
    prompts = [ev for s in sessions for ev in prompts_of(s)]
    surf = Counter(surface(s) for s in sessions if prompts_of(s))
    kept = got.get("conversations")
    return {
        "agent": agent,
        "recent": {"sessions": sum(1 for s in sessions if prompts_of(s)), "prompts": len(prompts),
                   "active_days": len({local_day(ev["t"]) for ev in prompts if ev.get("t")})},
        "surfaces": {k: surf.get(k, 0) for k in SURFACES},
        "year": {"first_use": y.get("first_use"), "prompts": y.get("prompts"), "sessions": y.get("sessions"),
                 "launches": y.get("launches"), "projects": y.get("projects"), "queued_messages": y.get("queued_messages"),
                 "source": y.get("source")},
        "coverage": coverage(got, w),
        "conversations": {**kept, "from": kept["from"].isoformat(), "to": kept["to"].isoformat()} if kept else None,
        "usage": token_use(got),
    }


def clock_and_streaks(year_times: list[float], recent_times: list[float]) -> tuple[dict, dict]:
    times, window = (year_times, "year") if year_times else (recent_times, "recent")
    hours, weekdays = [0] * 24, [0] * 7
    per_day: Counter = Counter()
    for t in times:
        d = datetime.fromtimestamp(t)
        hours[d.hour] += 1
        weekdays[d.weekday()] += 1
        per_day[d.date()] += 1
    busiest = max(per_day.items(), key=lambda kv: (kv[1], kv[0])) if per_day else None
    first = datetime.fromtimestamp(min(times)) if times else None
    streaks = {"window": window, "longest": longest_streak(set(per_day)), "active_days": len(per_day),
               "busiest_day": {"date": busiest[0].isoformat(), "prompts": busiest[1]} if busiest else None,
               "first_prompt": {"date": first.date().isoformat(), "minute": first.hour * 60 + first.minute} if first else None}
    return {"window": window, "hours": hours, "weekdays": weekdays}, streaks


def months(year: int, year_times: list[float], coverage_start: float | None, today: date, unsure_before: date | None = None) -> list:
    """Prompts per month; null for months no agent's data reaches, so a missing month never reads as zero.

    `unsure_before` is where an agent with an incomplete log starts to count: an empty month before it is null too,
    since that agent may have been busy then.
    """
    counts = Counter(datetime.fromtimestamp(t).month for t in year_times if datetime.fromtimestamp(t).year == year)
    first = datetime.fromtimestamp(coverage_start).date() if coverage_start else None
    out = []
    for m in range(1, 13):
        month_end = (date(year, m + 1, 1) if m < 12 else date(year + 1, 1, 1)) - timedelta(days=1)
        if date(year, m, 1) > today or (first and month_end < first) or first is None:
            out.append(None)
        elif not counts.get(m) and unsure_before and date(year, m, 1) < unsure_before:
            out.append(None)
        else:
            out.append(counts.get(m, 0))
    return out


def collect(sessions: list[dict], labels: dict) -> dict:
    """Everything counted from the recent window's sessions, across the chosen agents."""
    prompts = [ev for s in sessions for ev in prompts_of(s)]
    tools = [ev for s in sessions for ev in s["events"] if ev.get("k") == "tool" and not ev.get("sub")]
    edits = [ev for s in sessions for ev in s["events"] if is_edit(ev)]

    models: Counter = Counter()
    tok = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for s in sessions:
        for part in (s.get("replies"), s.get("subagent_replies")):
            if not part:
                continue
            for m, n in (part.get("models") or {}).items():
                models[model_slug(m)] += n
            for k in tok:
                tok[k] += int((part.get("tokens") or {}).get(k) or 0)

    files = set()
    langs: Counter = Counter()
    for ev in edits:
        for f in ev.get("files") or [ev.get("file")]:
            if not f:
                continue
            files.add(f.replace("\\", "/").lower())
            lang = language_of(f)
            if lang:
                langs[lang] += 1

    commands: Counter = Counter()
    kinds: Counter = Counter()
    skills = set()
    for ev in tools:
        kinds[tool_kind(ev.get("raw_name") or ev.get("name"))] += 1
        if ev.get("name") in SHELL_TOOLS and ev.get("cmd"):
            c = command_of(ev["cmd"])
            if c:
                commands[c] += 1
        if ev.get("skill"):
            skills.add(ev["skill"])
    browser = kinds.get("browser", 0)
    mcp = sum(1 for ev in tools if str(ev.get("name") or "").startswith("mcp__"))

    durations, stretches = [], []
    for s in sessions:
        ts = [ev["t"] for ev in s["events"] if ev.get("t") and not ev.get("sub")]
        if prompts_of(s) and ts:
            durations.append(active_minutes(ts))
            stretches.append(longest_stretch(ts))
    intervals = agent_intervals(sessions)

    texts = [ev.get("text") or "" for ev in prompts if ev.get("via") in ("prompt", "queued")]
    owns = [own_text(t) for t in texts]
    marked = [marks(t) for t in texts]
    own = [ev for s in sessions for ev in own_prompts(s)]
    said = Counter(name for ev in own if ev.get("via") in ("prompt", "queued") for name in marks(ev.get("text"))[0])
    openers = Counter(w for _, w, _ in marked if w)
    top_opener = openers.most_common(1)[0] if openers else None
    shortest = min((o for o in owns if o), key=len, default=None)
    word_counts = [word_count(t) for t in texts if own_text(t)]

    corrections = sum(1 for ev in own if (labels.get(ev.get("id")) or {}).get("type") == "correct")
    return {
        "models": top(models, 7, "model", "replies"),
        "tokens": {k: (v if any(tok.values()) else None) for k, v in tok.items()},
        "code": {"lines_added": sum(ev.get("add", 0) for ev in edits), "lines_removed": sum(ev.get("rem", 0) for ev in edits),
                 # one patch or command can change several files, and each is an edit
                 "files_touched": len(files), "edits": sum(max(1, len(ev.get("files") or [])) for ev in edits),
                 "words_typed": sum(word_count(ev.get("text")) for ev in prompts)},
        "sessions": {"longest_minutes": round(max(stretches)) if stretches else 0,
                     "median_minutes": round(statistics.median(durations)) if durations else 0,
                     "max_parallel": max_overlap(intervals) if intervals else (1 if sessions else 0),
                     "active_minutes": union_minutes(intervals),
                     "subagents": sum(1 for ev in tools if ev.get("name") in PARALLEL_TOOLS and not ev.get("rejected"))},
        "languages": [{"language": k, "edits": v} for k, v in langs.most_common(10)],
        "toolbelt": {"commands": top(commands, 7, "command", "runs"), "tools": top(kinds, 7, "tool", "uses"),
                     "browser_checks": browser, "mcp_calls": mcp, "skills": len(skills),
                     "hook_sessions": sum(1 for s in sessions if any(ev.get("k") == "hook" for ev in s["events"]))},
        "redirects": {"interrupts": sum(1 for s in sessions for ev in s["events"] if ev.get("k") == "interrupt"),
                      "rejections": sum(1 for ev in tools if ev.get("rejected") and ev.get("by") == "person"),
                      "corrections": corrections},
        "fun": {"please": said["please"], "thanks": said["thanks"],
                "opener": {"word": top_opener[0], "count": top_opener[1]} if top_opener and top_opener[1] >= 3 else None,
                "shortest_prompt": {"chars": len(shortest), "word": opener(shortest) if shortest and opener(shortest) == shortest.lower().strip(".!?, ").replace("'", "") else None} if shortest else None,
                "longest_prompt_words": min(max(word_counts, default=0), 200_000),  # the most the server takes
                "clears": sum(1 for s in sessions for ev in s["events"] if ev.get("k") == "clear"),
                "plan_mode": sum(1 for ev in tools if ev.get("name") == "ExitPlanMode"),
                "compactions": sum(1 for s in sessions for ev in s["events"] if ev.get("k") == "compact"),
                "projects": len({project_of(d) for d in {s["cwd"] for s in sessions if s.get("cwd") and prompts_of(s)}}),
                "it_works": said["it_works"], "questions": said["questions"],
                "absolutely_right": sum(s.get("absolutely_right") or 0 for s in sessions),
                "shouts": said["shouts"]},
    }


NIGHT_HOURS = (22, 23, 0, 1, 2, 3)
EARLY_HOURS = (5, 6, 7, 8)


def badges(p: dict) -> list[str]:
    """The badges the payload's own numbers earn, by the same rules the server checks; it adds Token Whale itself."""
    h, w = p["clock"]["hours"], p["clock"]["weekdays"]
    total, days = sum(h), sum(w)
    prompts = sum(a["recent"]["prompts"] for a in p["agents"])
    out = []
    if total and sum(h[i] for i in NIGHT_HOURS) / total >= 0.4:
        out.append("night_owl")
    if total and sum(h[i] for i in EARLY_HOURS) / total >= 0.25:
        out.append("early_bird")
    if days and (w[5] + w[6]) / days >= 0.25:
        out.append("weekend_warrior")
    if prompts and p["code"]["words_typed"] and p["code"]["words_typed"] / prompts <= 12:
        out.append("speedrunner")
    if sum(1 for lang in p["languages"] if lang["edits"] > 0 and lang["language"] not in NOT_PROGRAMMING) >= 5:
        out.append("polyglot")
    if sum(1 for a in p["agents"] if a["recent"]["prompts"] > 0 or a["recent"]["sessions"] > 0) >= 2:
        out.append("multi_agent")
    if max(p["streaks"].get("longest") or 0, (p.get("activity") or {}).get("longest_streak") or 0) >= 14:
        out.append("streak_master")
    return out
