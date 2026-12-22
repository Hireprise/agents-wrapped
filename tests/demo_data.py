"""Made-up stats, one profile per type, to check every card design without anyone's logs (`wrapped.py demo`).

Each profile also exercises an edge: an agent without token counts (Cursor), one without model names
(Antigravity), several agents, tiny numbers, huge numbers, a long type name.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import aw_world  # noqa: E402
from aw_stats import AGENT_NAMES, TYPE_NAMES  # noqa: E402
from pp_common import DIMENSIONS, SUBSKILLS, level_word  # noqa: E402

# hour-of-day shapes: office, night owl, early bird, spread
SHAPES = {
    "office": [1, 0, 0, 0, 0, 0, 2, 6, 18, 40, 62, 70, 44, 58, 66, 60, 48, 30, 18, 14, 10, 6, 3, 2],
    "night": [40, 32, 22, 12, 6, 2, 0, 0, 2, 6, 10, 14, 12, 16, 18, 20, 24, 30, 38, 44, 52, 60, 66, 58],
    "early": [0, 0, 0, 0, 4, 30, 58, 66, 52, 40, 32, 28, 16, 20, 18, 14, 10, 6, 4, 2, 1, 0, 0, 0],
    "spread": [8, 4, 2, 1, 1, 2, 6, 12, 20, 26, 30, 32, 28, 30, 30, 28, 26, 24, 22, 20, 18, 16, 12, 10],
}

PROFILES = {
    "orchestrator": dict(agents=[("claude-code", 1120), ("codex", 640)], surfaces=[("Terminal", 140), ("VS Code", 22)],
                         models=[("Sonnet 5.5", 30200), ("Opus 5.5", 9800), ("GPT-5.5 Codex", 4100)], out=38_200_000,
                         cache=(6_100_000_000, 150_000_000), added=112_000, removed=30_100, files=1460,
                         langs=[("TypeScript", 61000), ("Go", 38000), ("Python", 22000), ("SQL", 9000), ("Markdown", 6000)],
                         shape="night", streak=31, days=64, sessions=162, projects=11, subagents=384, plans=22, please=23,
                         thanks=41, no=97, first=("can", 58), shortest="ok", badges=["Night Owl", "Multi-Agent", "Polyglot"]),
    "architect": dict(agents=[("codex", 612)], surfaces=[("Terminal", 61)], models=[("GPT-5.5 Codex", 5400), ("GPT-5.5", 900)],
                      out=9_400_000, cache=(410_000_000, 0), added=31_220, removed=9_870, files=388,
                      langs=[("Go", 14000), ("TypeScript", 9000), ("SQL", 3000), ("Markdown", 2600)], shape="office", streak=8,
                      days=41, sessions=61, projects=4, subagents=0, plans=58, please=0, thanks=12, no=21, first=("plan", 88),
                      shortest="go", badges=["Early Bird"]),
    "pair_programmer": dict(agents=[("cursor", 2410)], surfaces=[("Cursor app", 140)], models=[("Sonnet 5.5", 3100), ("Composer 2", 2200)],
                            out=0, cache=(0, 0), added=48_110, removed=30_420, files=902,
                            langs=[("TypeScript", 30000), ("CSS", 9000), ("JSON", 4000)], shape="spread", streak=27,
                            days=88, sessions=140, projects=6, subagents=0, plans=0, please=41, thanks=77, no=302,
                            first=("now", 160), shortest=None, shortest_chars=2, badges=["Streak Master"]),
    "reviewer": dict(agents=[("gemini-cli", 380), ("claude-code", 120)], surfaces=[("Terminal", 52)],
                     models=[("Gemini 3 Pro", 2900), ("Sonnet 5.5", 800), ("Gemini 3 Flash", 400)], out=5_200_000,
                     cache=(280_000_000, 0), added=12_900, removed=8_800, files=210,
                     langs=[("Rust", 7000), ("Python", 3000), ("YAML", 900)], shape="office", streak=6, days=33,
                     sessions=52, projects=3, subagents=2, plans=3, please=2, thanks=0, no=88, first=("review", 61),
                     shortest="lgtm", badges=["Multi-Agent"]),
    "investigator": dict(agents=[("claude-code", 41)], surfaces=[("Terminal", 3)], models=[("Sonnet 5.5", 160)], out=310_000,
                         cache=(9_100_000, 400_000), added=1_240, removed=180, files=17, langs=[("Python", 900), ("Markdown", 300)],
                         shape="early", streak=2, days=4, sessions=3, projects=1, subagents=0, plans=0, please=0, thanks=1,
                         no=1, first=("why", 12), shortest="why?", badges=["Early Bird"]),
    "delegator": dict(agents=[("antigravity", 520), ("claude-code", 90)], surfaces=[("Terminal", 58)], models=[], out=3_100_000,
                      cache=(0, 0), added=58_400, removed=4_100, files=640,
                      langs=[("Dart", 30000), ("Kotlin", 12000), ("Swift", 9000), ("Markdown", 2000)], shape="spread", streak=11,
                      days=37, sessions=58, projects=7, subagents=4, plans=0, please=0, thanks=0, no=9, first=("add", 140),
                      shortest="y", badges=["Streak Master", "Speedrunner"]),
    "vibe_coder": dict(agents=[("claude-code", 3880)], surfaces=[("Desktop app", 190), ("Terminal", 40)],
                       models=[("Opus 5.5", 72000), ("Sonnet 5.5", 9000)], out=1_480_000_000, cache=(91_000_000_000, 2_100_000_000),
                       added=1_920_000, removed=410_000, files=8_800,
                       langs=[("TypeScript", 900000), ("JavaScript", 400000), ("CSS", 200000), ("HTML", 100000), ("Python", 80000)],
                       shape="night", streak=63, days=210, sessions=230, projects=31, subagents=1210, plans=2, please=0,
                       thanks=0, no=14, first=("make", 900), shortest="a", badges=["Night Owl", "Weekend Warrior", "Polyglot"]),
    "shapeshifter": dict(agents=[("claude-code", 400), ("codex", 300), ("gemini-cli", 120), ("grok-build", 80)],
                         surfaces=[("Terminal", 40), ("VS Code", 30)], models=[("Opus 5.5", 2000), ("GPT-5.5", 1700), ("Gemini 3 Pro", 600)],
                         out=12_000_000, cache=(600_000_000, 20_000_000), added=40_000, removed=12_000, files=500,
                         langs=[("Java", 15000), ("Kotlin", 9000), ("Python", 8000), ("Shell", 2000), ("C#", 1500)], shape="spread",
                         streak=5, days=60, sessions=110, projects=12, subagents=6, plans=4, please=12, thanks=9, no=40,
                         first=("fix", 70), shortest="ok", badges=["Multi-Agent", "Polyglot"]),
}

# top skill (name, runs, skills used); under 3 runs the tile stays off
SKILLS = {"orchestrator": ("webapp-testing", 31, 11), "reviewer": ("code-review", 64, 3), "vibe_coder": ("frontend-design", 120, 14),
          "investigator": ("deep-research", 2, 1), "shapeshifter": ("my-team-deploy-helper", 7, 5)}
# level and the dimension offsets of the made-up evaluation; None = too few tasks for a level
LEVELS = {"orchestrator": (4, 74), "architect": (3, 68), "pair_programmer": (2, 49), "reviewer": (3, 63), "investigator": (None, 40),
          "delegator": (2, 52), "vibe_coder": (1, 31), "shapeshifter": (2, 46)}
OFFSETS = (6, -4, 3, -8, 10, -2, 12, -6)
TECH = {"orchestrator": ["Gin", "Next.js", "React", "PostgreSQL", "Redis", "AWS", "Docker", "Playwright"],
        "architect": ["Gin", "PostgreSQL", "React", "Docker", "Kubernetes"], "pair_programmer": ["Next.js", "React", "Tailwind CSS", "Prisma"],
        "reviewer": ["Axum", "Tokio", "FastAPI", "GitHub Actions"], "investigator": [],
        "delegator": ["Flutter", "Firebase", "Riverpod"], "vibe_coder": ["Next.js", "React", "Supabase", "Stripe", "Vercel", "Tailwind CSS"],
        "shapeshifter": ["Spring Boot", "Ktor", "Django", "Docker"]}


def stack(key: str, p: dict) -> dict:
    total = sum(n for _, n in p["langs"]) or 1
    techs = TECH[key]
    return {"languages": [{"name": n, "lines": c, "edits": c // 40, "share": round(c / total, 3)} for n, c in p["langs"]],
            "technologies": [{"name": t, "kind": "backend", "share": round(1 - i * 0.1, 3), "projects": max(1, 3 - i)} for i, t in enumerate(techs)],
            "tools": [{"name": "git", "runs": 610}, {"name": "npm", "runs": 220}, {"name": "pytest", "runs": 140}][:0 if key == "investigator" else 3],
            "projects_read": 0 if key == "investigator" else 3, "prompts_in_projects_read": 100}


def evaluation(key: str) -> dict:
    """A scorecard shaped like Pairprint's, for the report's private section; the tiny profile has too few tasks for most of it."""
    lv, base = LEVELS[key]
    tiny = lv is None
    dims = {}
    for i, (d, off) in enumerate(zip(DIMENSIONS, OFFSETS)):
        score = None if tiny and i % 3 else max(4, min(96, base + off))
        dims[d] = {"score": score, "confidence": None if score is None else ("low" if tiny or i == 6 else "medium" if i % 2 else "high"),
                   "tasks": 3 if tiny else 40 + 7 * i, "distribution": [2, 5, 12, 14, 7], "level": level_word(score)}
    sub = {}
    for name, group in SUBSKILLS.items():
        vals = [dims[d]["score"] / 25 for d in group if dims[d]["score"] is not None]
        sub[name] = round(sum(vals) / len(vals), 1) if vals else None
    level = ({"value": None, "name": None, "basis": "fewer than 5 small-or-larger tasks seen", "note": None, "distribution": {}} if tiny else
             {"value": lv, "name": ["Reactive", "Guided", "Directing", "Strategic"][lv - 1],
              "basis": f"6{lv}% of task weight at L{lv} or above", "note": None, "distribution": {1: 0.1, 2: 0.3, 3: 0.4, 4: 0.2}})
    card = {"spec": "pp-1", "prompt_version": "pp-label-1", "tier": "self_reported", "level": level, "subskills": sub,
            "dimensions": dims, "archetype": {"primary": key, "fit": 0.8, "secondary": None, "fit_2": None},
            "labels": {"model": 0, "pattern": 400, "model_share_in_tasks": 0.0}, "publishable": not tiny,
            "window": {"sessions": 3 if tiny else 90, "days": 30, "tasks": 4 if tiny else 220, "tasks_by_size": {}, "human_turns": 41}}
    return {"method": "patterns", "scorecard": card, "drivers": {}, "measures": {}, "integrity": {}, "stack": stack(key, PROFILES[key])}


# Claude Code list-price value per active day, then agent hours, median and longest turn in seconds (no timing for Cursor)
PACE = {"orchestrator": (41.0, 190, 120, 5400), "architect": (0, 60, 70, 2400), "pair_programmer": (0, 0, 0, 0),
        "reviewer": (3.1, 30, 95, 1500), "investigator": (2.0, 1.5, 40, 300), "delegator": (1.2, 80, 60, 3600),
        "vibe_coder": (310, 2100, 140, 18400), "shapeshifter": (12, 140, 60, 2000)}


# hours a day with agents, made up per type
DAY_HOURS = {"orchestrator": 6.2, "architect": 3.4, "pair_programmer": 2.8, "reviewer": 3.1, "investigator": 1.3,
             "delegator": 3.7, "vibe_coder": 8.1, "shapeshifter": 0.6}


SECONDARY = {"orchestrator": "architect", "vibe_coder": "delegator", "reviewer": "investigator"}


def stats(key: str) -> dict:
    p = PROFILES[key]
    hours = [h * max(1, sum(n for _, n in p["agents"]) // 600) for h in SHAPES[p["shape"]]]
    prompts = sum(n for _, n in p["agents"])
    scale = prompts / max(1, sum(hours))
    hours = [round(h * scale) for h in hours]
    hours[hours.index(max(hours))] += prompts - sum(hours)
    peak = max(range(24), key=lambda h: (hours[h], -h))
    replies = sum(n for _, n in p["models"]) or 1
    out = p["out"]
    sec = SECONDARY.get(key)
    fits = {k: 0.2 for k in TYPE_NAMES if k != "shapeshifter"}
    if key != "shapeshifter":
        fits[key] = 0.8
    if sec:
        fits[sec] = 0.55
    total_lines = sum(n for _, n in p["langs"]) or 1
    st = {
        "window": {"from": "2026-10-24" if p["days"] < 120 else "2026-05-23", "to": "2026-12-21", "active_days": p["days"], "days": 365},
        "prompts": prompts, "sessions": p["sessions"], "projects": p["projects"],
        "agents": [{"key": k, "name": AGENT_NAMES[k], "prompts": n, "sessions": max(1, p["sessions"] * n // prompts), "share": n / prompts}
                   for k, n in p["agents"]],
        "surfaces": [{"name": n, "sessions": c} for n, c in p["surfaces"]],
        "models": [{"name": n, "replies": c, "share": c / replies, "output_tokens": round(out * c / replies)} for n, c in p["models"]],
        "tokens": {"output": out, "input": out // 9, "cache_read": p["cache"][0], "cache_write": p["cache"][1]} if out else {},
        "lines": {"added": p["added"], "removed": p["removed"], "files": p["files"],
                  "langs": [{"name": n, "lines": round(p["added"] * c / total_lines)} for n, c in p["langs"]],
                  "edits": [{"name": n, "edits": max(1, c // 40)} for n, c in p["langs"]], "top_lang": p["langs"][0][0]},
        "hours": hours, "weekdays": [prompts // 7] * 7,
        "clock": {"peak_hour": peak, "after_6pm": sum(hours[18:]) / prompts, "after_midnight": sum(hours[0:5]),
                  "night": sum(hours[h] for h in (22, 23, 0, 1, 2, 3, 4)) / prompts, "early": sum(hours[5:9]) / prompts,
                  "weekend": 0.3 if "Weekend Warrior" in p["badges"] else 0.1},
        "streak": {"longest": p["streak"], "busiest_day": "2026-12-02", "busiest_prompts": max(3, prompts // max(1, p["days"]) * 3),
                   "longest_session_h": 5.2},
        "fun": {"first_word": p["first"], "please": p["please"], "thanks": p["thanks"], "shortest": p["shortest"],
                "shortest_chars": p.get("shortest_chars") or len(p["shortest"] or ""), "longest_words": 649, "median_words": 11,
                "no_not_that": p["no"], "interrupts": p["no"] // 2, "rejections": p["no"] - p["no"] // 2,
                "subagents": p["subagents"], "plans": p["plans"], "clears": 9, "checks": 420 if key == "reviewer" else 60,
                "workflows": 30, "questions": 380 if key == "investigator" else 40, "shell_runs": 2400, "top_shell": ("git", 610),
                "top_skill": SKILLS[key][:2] if key in SKILLS else None, "skills_used": SKILLS[key][2] if key in SKILLS else 0},
        "type": {"key": key, "name": TYPE_NAMES[key], "fit": fits.get(key, 0.4), "secondary": sec, "secondary_name": TYPE_NAMES.get(sec), "near": None, "near_name": None, "near_fit": None,
                 "fits": fits, "tasks": 120, "measures": {"A": 0.6, "O": 0.5, "P": 0.4, "Q_turns": 0.2, "T": 3.4, "X": 0.3, "RO": 0.2}},
        "badges": p["badges"],
        "evaluation": evaluation(key),
        "lifetime": {"first_use": 1772409600.0, "launches": 318, "projects": 14} if any(k == "claude-code" for k, _ in p["agents"]) else None,
    }
    value, hrs, median, longest = PACE[key]
    claude_days = p["days"] if value else 0
    st["pace"] = {"tokens_per_active_day": round(out / p["days"]),
                  "lines_per_week": round(p["added"] / aw_world.weeks_between(st["window"]["from"], st["window"]["to"])),
                  "claude_value_usd": round(value * claude_days, 2), "claude_active_days": claude_days, "claude_value_per_day": value}
    day_h = DAY_HOURS[key]
    st["time"] = {"hours": round(day_h * p["days"], 1), "per_day": day_h, "longest_day": "2026-12-02",
                  "longest_day_h": round(day_h * 2.3, 1), "longest_stretch_h": 5.2}
    st["agent_time"] = {"hours": hrs, "turns": prompts if hrs else 0, "median_claude_s": median, "longest_claude_s": longest}
    st["world"] = aw_world.compare(st)
    st["sample"] = True  # made-up numbers: every card and the report say so
    return st
