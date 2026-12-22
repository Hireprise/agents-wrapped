"""The Wrapped's numbers: who the person is as an AI coder, and the counts behind each card.

Inputs are Pairprint sessions (the person's side) and aw_usage records (the agent's side).
Everything here is counting; card wording lives in aw_cards.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import aw_stack
import aw_world
import pp_labels
import pp_profile
import pp_tasks
from pp_common import BUILTIN_COMMANDS, EDIT_TOOLS, local_date, split_pastes

AGENT_NAMES = {"claude-code": "Claude Code", "codex": "Codex", "cursor": "Cursor", "grok-build": "Grok Build",
               "gemini-cli": "Gemini CLI", "antigravity": "Antigravity"}

LANGS = {
    ".py": "Python", ".pyi": "Python", ".ipynb": "Jupyter", ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".go": "Go", ".rs": "Rust",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".rb": "Ruby", ".php": "PHP", ".cs": "C#", ".cpp": "C++",
    ".cc": "C++", ".hpp": "C++", ".h": "C/C++", ".c": "C", ".swift": "Swift", ".scala": "Scala", ".sql": "SQL",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".ps1": "PowerShell", ".psm1": "PowerShell", ".vue": "Vue",
    ".svelte": "Svelte", ".dart": "Dart", ".ex": "Elixir", ".exs": "Elixir", ".lua": "Lua", ".r": "R", ".jl": "Julia",
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "CSS", ".sass": "CSS", ".less": "CSS", ".tf": "Terraform",
    ".hcl": "Terraform", ".md": "Markdown", ".mdx": "Markdown", ".rst": "Markdown", ".json": "JSON", ".jsonc": "JSON",
    ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML", ".txt": "Text", ".csv": "CSV", "dockerfile": "Dockerfile",
    "makefile": "Makefile", ".zig": "Zig", ".sol": "Solidity", ".clj": "Clojure", ".hs": "Haskell", ".ml": "OCaml",
    ".fs": "F#", ".m": "Objective-C", ".mm": "Objective-C", ".xml": "XML", ".gradle": "Gradle", ".proto": "Protobuf",
}
NOT_CODE = {"Markdown", "JSON", "YAML", "TOML", "Text", "CSV", "XML", "Other"}

TYPE_ORDER = ["orchestrator", "architect", "pair_programmer", "reviewer", "investigator", "delegator", "vibe_coder",
              "shapeshifter"]
TYPE_NAMES = {"orchestrator": "Orchestrator", "architect": "Architect", "pair_programmer": "Pair Programmer",
              "reviewer": "Reviewer", "investigator": "Investigator", "delegator": "Delegator", "vibe_coder": "Vibe Coder",
              "shapeshifter": "Shapeshifter"}

# Words safe to print on a card: a prompt's first word, or a whole short prompt, is shown only if made of these
COMMON_WORDS = {
    "fix", "add", "make", "why", "how", "what", "can", "could", "please", "update", "create", "write", "implement", "check",
    "run", "help", "so", "ok", "okay", "now", "let", "lets", "let's", "we", "the", "this", "is", "does", "do", "use", "remove",
    "change", "refactor", "debug", "test", "explain", "show", "look", "read", "review", "build", "deploy", "find", "give",
    "tell", "there", "it", "yes", "no", "great", "continue", "go", "try", "also", "and", "but", "hey", "hi", "wait", "still",
    "same", "where", "when", "are", "i", "my", "you", "in", "on", "for", "if", "ah", "hmm", "nice", "perfect", "good",
    "cool", "thanks", "thank", "pls", "plz", "next", "then", "again", "just", "should", "would", "will", "did", "have", "not",
    "dont", "don't", "move", "rename", "delete", "set", "install", "plan", "start", "stop", "commit", "push", "merge", "open",
    "see", "proceed", "done", "yep", "yeah", "nope", "sure", "lgtm", "ship", "that", "all", "both", "one", "two", "more",
    "less", "again", "same", "works", "worked", "broken", "wrong", "right", "true", "false", "y", "n", "k", "kk", "ty", "thx",
    "u", "ur", "up", "out", "a", "an", "to", "of", "with", "me", "us", "go", "on", "off", "ahead", "keep", "going", "great",
    "awesome", "love", "wow", "oops", "huh", "nah", "fine", "agreed", "approve", "approved", "ack", "it's", "its", "here",
}
PLEASE_RX = re.compile(r"\b(please|pls|plz)\b", re.I)
THANKS_RX = re.compile(r"\b(thanks|thank you|thankyou|thank u|thanx|thx|tnx|thnx|tysm|ty|cheers|appreciate it)\b", re.I)
WORD_RX = re.compile(r"[A-Za-z][A-Za-z']+")
FAMILIES = ("opus", "sonnet", "haiku", "fable", "mythos")


def model_name(mid: str) -> str:
    """claude-opus-5-5 -> Opus 5.5, gpt-5.1-codex-max -> GPT-5.1 Codex Max, gemini-2.5-pro -> Gemini 2.5 Pro."""
    m = re.sub(r"\[.*?\]", "", (mid or "").strip().lower())
    m = re.sub(r"^(anthropic|openai|google|models|us|eu)[./]", "", m)
    m = re.sub(r"(-|@)(\d{8}|latest|v\d+:\d+)$", "", m)
    for fam in FAMILIES:
        hit = re.match(rf"claude-{fam}-(\d+)(?:[-.](\d+))?", m) or re.match(rf"claude-(\d+)(?:[-.](\d+))?-{fam}", m)
        if hit:
            return f"{fam.title()} {hit.group(1)}" + (f".{hit.group(2)}" if hit.group(2) else "")
    if m.startswith("gpt-"):
        head, *rest = m[4:].split("-")
        return "GPT-" + head + "".join(" " + w.title() for w in rest)
    if re.match(r"^o\d", m):
        return m
    parts = [p for p in re.split(r"[-_]", m) if p]
    return " ".join(p if re.match(r"^\d", p) else p.title() for p in parts) or "Unknown"


def plain_words(text: str) -> bool:
    """True when every word is a common one (or a single letter or digit), so the text can't hold a name or a secret."""
    words = re.findall(r"[^\s.,!?:;()\"]+", text.lower())
    return 0 < len(words) <= 4 and len(text) <= 24 and all(w in COMMON_WORDS or re.fullmatch(r"[a-z0-9]", w) for w in words)


def lang_of(ext: str) -> str:
    return LANGS.get(ext, "Other")


def streaks(dates: list[str]) -> int:
    best = run = 0
    prev = None
    for d in sorted(set(dates)):
        day = datetime.strptime(d, "%Y-%m-%d").date()
        run = run + 1 if prev is not None and day - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = day
    return best


def numbers_only(v):
    """Drops strings and lists of strings (example commands, quotes) from Pairprint's drivers; keeps counts and shares."""
    if isinstance(v, dict):
        out = {k: numbers_only(x) for k, x in v.items() if not isinstance(x, (str, list))}
        return {k: x for k, x in out.items() if x is not None and x != {}}
    return v if isinstance(v, (int, float, bool)) else None


def archetype(inter: list[dict], model_labels: dict | None = None) -> dict:
    """Pairprint's scoring: on patterns alone by default, as `pairprint run` does; with the model's labels after Sharpen.
    Autopilot becomes the Vibe Coder. The full scorecard is kept as the private AI-fluency evaluation."""
    model_labels = model_labels or {}
    labels = {**pp_labels.pattern_labels(inter), **model_labels}
    tasks = [pp_tasks.analyse(t, labels) for s in inter for t in pp_tasks.segment(s, labels)]
    in_tasks = [ev["id"] for s in inter for ev in s["events"] if ev.get("k") == "human"]
    n_model = sum(1 for i in in_tasks if i in model_labels)
    label_stats = {"model": n_model, "pattern": len(in_tasks) - n_model,
                   "model_share_in_tasks": round(n_model / len(in_tasks), 3) if in_tasks else 0.0}
    card, detail = pp_profile.build(inter, tasks, label_stats)
    fits = dict(detail["archetype"]["fits"])
    fits["vibe_coder"] = fits.pop("autopilot", 0.0)
    m = detail["archetype"]["measures"]
    evaluation = {"method": "labelled" if n_model else "patterns", "scorecard": card,
                  "drivers": numbers_only(detail.get("drivers") or {}), "measures": numbers_only(m),
                  "integrity": numbers_only(detail.get("integrity") or {})}
    return {**pick_types(fits), "fits": fits, "tasks": len(tasks),
            "measures": {k: m.get(k) for k in ("A", "O", "P", "Q_turns", "T", "X", "RO")}, "evaluation": evaluation}


NEAR_GAP = 0.05  # a runner-up this close to the winner is named on the card ("a hair from")
NEAR_MIN = 0.4


def pick_types(fits: dict) -> dict:
    """The type is the best fit at 0.5 or more (Shapeshifter if none); a second fit at 0.5 or more is the secondary.
    A runner-up within NEAR_GAP of the winner is the near type: the call was close, and the card says so."""
    ranked = sorted(fits.items(), key=lambda kv: (-kv[1], kv[0] == "vibe_coder", TYPE_ORDER.index(kv[0])))
    primary = ranked[0][0] if ranked and ranked[0][1] >= 0.5 else "shapeshifter"
    fit = ranked[0][1] if ranked else 0.0
    second = ranked[1] if len(ranked) > 1 else (None, 0.0)
    secondary = second[0] if primary != "shapeshifter" and second[1] >= 0.5 else None
    near = (second[0] if primary != "shapeshifter" and second[0] and second[1] >= NEAR_MIN
            and fit - second[1] <= NEAR_GAP + 1e-9 else None)
    return {"key": primary, "name": TYPE_NAMES[primary], "fit": fit,
            "secondary": secondary, "secondary_name": TYPE_NAMES.get(secondary),
            "near": near, "near_name": TYPE_NAMES.get(near), "near_fit": second[1] if near else None}


# typed commands that come with the agents themselves (Claude Code's list, plus Gemini CLI's and Codex's), not skills
NOT_SKILLS = {c.lstrip("/") for c in BUILTIN_COMMANDS} | {
    "about", "approvals", "auth", "chat", "compress", "copy", "corgi", "diff", "directory", "docs", "editor", "extensions",
    "mention", "new", "privacy", "restore", "review", "settings", "stats", "tools"}


def skill_name(raw: str) -> str:
    """`/plugin:skill args` -> skill: the last part of the name, without the plugin or a leading slash."""
    name = (raw or "").strip().split()[0] if (raw or "").strip() else ""
    return name.lstrip("/").split(":")[-1].lower()


AWAY_S = 30 * 60  # a pause longer than this inside a turn is the person away, not the agent working


def agent_time(inter: list[dict]) -> dict:
    """How long the agents worked: each prompt until the agent's last step before the next prompt, cut at a long pause.
    Turns copied into a resumed session count once."""
    seen, durs = set(), []
    for s in inter:
        evs = sorted((e for e in s["events"] if e.get("t")), key=lambda e: e["t"])
        for i, ev in enumerate(evs):
            if ev.get("k") != "human" or (s["tool"], round(ev["t"], 1)) in seen:
                continue
            seen.add((s["tool"], round(ev["t"], 1)))
            last = ev["t"]
            for nxt in evs[i + 1:]:
                if nxt.get("k") == "human" or nxt["t"] - last > AWAY_S:
                    break
                last = nxt["t"]
            if last > ev["t"]:
                durs.append((last - ev["t"], s["tool"]))
    claude = sorted(d for d, tool in durs if tool == "claude-code")
    return {"hours": round(sum(d for d, _ in durs) / 3600, 1), "turns": len(durs),
            "median_claude_s": round(claude[len(claude) // 2]) if claude else 0, "longest_claude_s": round(claude[-1]) if claude else 0}


BREAK_S = 15 * 60  # a gap this long between any two steps, yours or the agent's, is a break (WakaTime's default)


def time_with_agents(inter: list[dict], active_days: int) -> dict:
    """Clock time with an agent working or you typing: sessions side by side count once, and a gap over 15 minutes is a break."""
    ts = sorted({round(ev["t"], 1) for s in inter for ev in s["events"] if ev.get("t")})
    per_day, stretch, longest = Counter(), 0.0, 0.0
    for a, b in zip(ts, ts[1:]):
        if b - a > BREAK_S:
            stretch = 0.0
            continue
        per_day[local_date(a)] += b - a
        stretch += b - a
        longest = max(longest, stretch)
    total = sum(per_day.values())
    day, most = max(per_day.items(), key=lambda x: (x[1], x[0])) if per_day else (None, 0.0)
    return {"hours": round(total / 3600, 1), "per_day": round(total / 3600 / max(1, active_days), 1),
            "longest_day": day, "longest_day_h": round(most / 3600, 1), "longest_stretch_h": round(longest / 3600, 1)}


def build(sessions: list[dict], usage: list[dict], lifetime: dict | None, days: int, model_labels: dict | None = None) -> dict | None:
    inter = [s for s in sessions if not s.get("script") and any(ev.get("k") == "human" for ev in s["events"])]
    usage = [u for u in usage if not u.get("script")]
    prompts, keys = [], set()
    for s in inter:
        for ev in s["events"]:
            if ev.get("k") != "human" or ev.get("via") not in ("prompt", "queued", "command") or not ev.get("t"):
                continue
            # a resumed or forked session repeats earlier prompts in its own file
            key = (s["tool"], round(ev["t"], 1), (ev.get("text") or "")[:200])
            if key not in keys:
                keys.add(key)
                prompts.append((s, ev))
    if not prompts:
        return None
    times = [ev["t"] for _, ev in prompts]
    dates = [local_date(t) for t in times]
    hours = Counter(datetime.fromtimestamp(t).hour for t in times)
    weekdays = Counter(datetime.fromtimestamp(t).weekday() for t in times)
    n = len(prompts)

    by_agent = Counter(s["tool"] for s, _ in prompts)
    sess_by_agent = Counter(tool for tool, _ in {(s["tool"], s["id"]) for s in inter})
    agents = [{"key": k, "name": AGENT_NAMES.get(k, k), "prompts": v, "sessions": sess_by_agent[k], "share": v / n}
              for k, v in by_agent.most_common()]
    top_agent = agents[0]["key"]
    surfaces = Counter(u["surface"] for u in usage if u["agent"] == top_agent and u.get("surface"))

    replies, out_tokens, tokens = Counter(), Counter(), Counter()
    added = removed = 0
    lines_lang, edits_lang, files, tools, shell = Counter(), Counter(), set(), Counter(), Counter()
    for u in usage:
        for mid, c in u["replies"].items():
            if mid:
                replies[model_name(mid)] += c
        for mid, c in u["out_by_model"].items():
            if mid:
                out_tokens[model_name(mid)] += c
        tokens.update(u["tokens"])
        added += u["added"]
        removed += u["removed"]
        for ext, c in u["lines_by_ext"].items():
            lines_lang[lang_of(ext)] += c
        for ext, c in u["edits_by_ext"].items():
            edits_lang[lang_of(ext)] += c
        files |= u["files"]
        tools.update(u["tools"])
        shell.update(u["shell"])
    total_replies = sum(replies.values())
    models = [{"name": k, "replies": v, "share": v / total_replies if total_replies else 0.0, "output_tokens": out_tokens[k]}
              for k, v in replies.most_common()]
    code_langs = [(k, v) for k, v in lines_lang.most_common() if k not in NOT_CODE]
    top_lang = code_langs[0][0] if code_langs else (lines_lang.most_common(1)[0][0] if lines_lang else None)

    own = [(ev, split_pastes(ev.get("text") or "")[0].strip()) for _, ev in prompts if ev.get("via") == "prompt"]
    own = [(ev, t) for ev, t in own if t]
    words = [len(t.split()) for _, t in own]
    first_words = Counter()
    for _, t in own:
        w = WORD_RX.match(t)
        if w and len(w.group(0)) >= 2 and w.group(0).lower() in COMMON_WORDS:
            first_words[w.group(0).lower()] += 1
    shortest = min(own, key=lambda p: (len(p[1]), p[0]["t"]))[1] if own else None
    shortest_chars = len(shortest) if shortest else 0
    if shortest and not plain_words(shortest):
        shortest = None
    events = [ev for s in inter for ev in s["events"]]
    interrupts = sum(1 for ev in events if ev.get("k") == "interrupt")
    rejections = sum(1 for ev in events if ev.get("k") == "tool" and ev.get("rejected"))
    plans = sum(1 for ev in events if ev.get("k") == "tool" and ev.get("name") == "ExitPlanMode" and ev.get("plan_ok"))
    clears = sum(1 for ev in events if ev.get("k") == "clear")
    checks = sum(1 for ev in events if ev.get("k") in ("tool", "human_cmd") and ev.get("cls") in ("test", "check", "build"))
    workflows = sum(1 for ev in events if ev.get("k") == "human" and ev.get("via") == "command") + tools["Skill"]
    subagents = tools["Agent"] + tools["Task"] + tools["spawn_agent"]
    questions = sum(1 for _, t in own if "?" in t)
    skills = Counter()
    for ev in events:
        if ev.get("k") == "tool" and ev.get("skill"):
            skills[skill_name(ev["skill"])] += 1
        elif ev.get("k") == "human" and ev.get("via") == "command" and ev.get("cmd") and skill_name(ev["cmd"]) not in NOT_SKILLS:
            skills[skill_name(ev["cmd"])] += 1
    skills.pop("", None)
    top_skill = skills.most_common(1)[0] if skills else None
    projects = {(s.get("cwd") or "").replace("\\", "/").rstrip("/").lower() for s in inter if s.get("cwd")}

    together = time_with_agents(inter, len(set(dates)))
    per_day = Counter(dates)
    busiest = per_day.most_common(1)[0]

    night = sum(hours[h] for h in (22, 23, 0, 1, 2, 3, 4)) / n
    early = sum(hours[h] for h in (5, 6, 7, 8)) / n
    weekend = (weekdays[5] + weekdays[6]) / n
    median_words = statistics.median(words) if words else None
    arch = archetype(inter, model_labels)
    evaluation = arch.pop("evaluation")
    edits = [(s.get("cwd") or "", f) for s in inter for ev in s["events"]
             if ev.get("k") == "tool" and ev.get("name") in EDIT_TOOLS and not ev.get("scratch") and not ev.get("rejected")
             for f in (ev.get("files") or [ev.get("file")]) if f]
    stack = aw_stack.build(Counter(s.get("cwd") or "" for s, _ in prompts), edits, lines_lang, edits_lang, shell, NOT_CODE)
    evaluation["stack"] = stack
    badges = []
    if night >= 0.25:
        badges.append("Night Owl")
    if early >= 0.2:
        badges.append("Early Bird")
    if weekend >= 0.25:
        badges.append("Weekend Warrior")
    if streaks(dates) >= 10:
        badges.append("Streak Master")
    if len(agents) >= 2 and agents[1]["share"] >= 0.05:
        badges.append("Multi-Agent")
    if len([k for k, v in code_langs if v >= 20]) >= 5:
        badges.append("Polyglot")
    if median_words is not None and median_words <= 12:
        badges.append("Speedrunner")
    if together["longest_stretch_h"] >= 4:
        badges.append("Marathoner")

    claude_days = len({local_date(ev["t"]) for s, ev in prompts if s["tool"] == "claude-code"})
    claude_value = aw_world.claude_value(usage, model_name)
    pace = {"tokens_per_active_day": round(tokens.get("output", 0) / len(set(dates))),
            "lines_per_week": round(added / aw_world.weeks_between(min(dates), max(dates))),
            "claude_value_usd": round(claude_value, 2), "claude_active_days": claude_days,
            "claude_value_per_day": round(claude_value / claude_days, 2) if claude_days else 0}
    st = {
        "window": {"from": min(dates), "to": max(dates), "active_days": len(set(dates)), "days": days},
        "prompts": n, "sessions": sum(sess_by_agent.values()), "projects": len(projects),
        "agents": agents, "surfaces": [{"name": k, "sessions": v} for k, v in surfaces.most_common()],
        "models": models, "tokens": dict(tokens),
        "lines": {"added": added, "removed": removed, "files": len(files),
                  "langs": [{"name": k, "lines": v} for k, v in lines_lang.most_common() if v],
                  "edits": [{"name": k, "edits": v} for k, v in edits_lang.most_common()], "top_lang": top_lang},
        "hours": [hours[h] for h in range(24)], "weekdays": [weekdays[d] for d in range(7)],
        "clock": {"peak_hour": max(range(24), key=lambda h: (hours[h], -h)), "after_6pm": sum(hours[h] for h in range(18, 24)) / n,
                  "after_midnight": sum(hours[h] for h in range(0, 5)), "night": night, "early": early, "weekend": weekend},
        "streak": {"longest": streaks(dates), "busiest_day": busiest[0], "busiest_prompts": busiest[1],
                   "longest_session_h": together["longest_stretch_h"]},
        "time": together,
        "fun": {"first_word": first_words.most_common(1)[0] if first_words else None,
                "please": sum(1 for _, t in own if PLEASE_RX.search(t)), "thanks": sum(1 for _, t in own if THANKS_RX.search(t)),
                "shortest": shortest, "shortest_chars": shortest_chars, "longest_words": max(words) if words else 0, "median_words": median_words,
                "no_not_that": interrupts + rejections, "interrupts": interrupts, "rejections": rejections,
                "subagents": subagents, "plans": plans, "clears": clears, "checks": checks, "workflows": workflows,
                "questions": questions, "shell_runs": sum(shell.values()),
                "top_skill": top_skill, "skills_used": len(skills),
                "top_shell": shell.most_common(1)[0] if shell else None},
        "type": arch, "badges": badges, "lifetime": lifetime, "evaluation": evaluation,
        "pace": pace, "agent_time": agent_time(inter),
    }
    st["world"] = aw_world.compare(st)
    return st
