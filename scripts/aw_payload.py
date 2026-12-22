"""payload.json: what the upload will send once the API exists (contract agent-wrapped.v1).

Numbers, enums and allowlisted names only. No prompt text, paths, project or repo names.
Anything not on a list becomes "other", so a custom script name or a client's codename can't leak.
"""
from __future__ import annotations

import re

from aw_stats import AGENT_NAMES, COMMON_WORDS, LANGS, TYPE_NAMES

CONTRACT = "agent-wrapped.v1"
SURFACES = {"Terminal", "VS Code", "Desktop app", "JetBrains", "Web", "Cursor app", "Grok Build app", "Codex app", "ChatGPT app"}
MODEL_RX = re.compile(r"^(Opus|Sonnet|Haiku|Fable|Mythos) \d+(\.\d+)?$|^GPT-[\w.]+( (Codex|Mini|Max|Pro|Nano|High|Low|Medium))*$|"
                      r"^Gemini [\d.]+( (Pro|Flash|Flash Lite|Ultra))?$|^Grok [\w. ]{1,20}$|^o\d[\w-]*$|^Composer( \d+)?$")
LANG_SET = set(LANGS.values()) | {"Other"}
# public skills whose names can travel; a skill the person wrote or installed from elsewhere is sent as "custom"
PUBLIC_SKILLS = {"skill-creator", "docx", "pdf", "pptx", "xlsx", "docs", "frontend-design", "chrome-browser", "deep-research",
                 "mcp-builder", "webapp-testing", "canvas-design", "algorithmic-art", "brand-guidelines", "internal-comms",
                 "theme-factory", "web-artifacts-builder", "slack-gif-creator", "code-review", "security-review", "simplify",
                 "claude-api", "update-config", "loop", "schedule", "init", "agent-wrapped", "pairprint", "find-skills",
                 "hyperframes", "impeccable", "remotion-best-practices", "dataviz", "web-design-guidelines"}
DIM_KEYS = ("score", "level", "confidence", "tasks", "episodes", "sessions", "points", "raw", "distribution", "minimum")


def _model(name: str) -> str:
    return name if MODEL_RX.match(name or "") else "other"


def evaluation(ev: dict | None) -> dict | None:
    """The private AI-fluency evaluation (Pairprint's scorecard): scores, counts and shares only. Never shown on a card;
    for the person's HirePrise profile, which is theirs to keep private or make public."""
    if not ev:
        return None
    c = ev["scorecard"]
    lv, arch, w = c["level"], c["archetype"], c["window"]
    return {
        "visibility": "private", "method": ev["method"], "spec": c.get("spec"), "prompt_version": c.get("prompt_version"),
        "tier": c.get("tier"),
        "level": {"value": lv.get("value"), "name": lv.get("name"), "distribution": lv.get("distribution") or {},
                  "capped": bool(lv.get("note"))},
        "subskills": c.get("subskills") or {},
        "dimensions": {d: {k: v[k] for k in DIM_KEYS if k in v} for d, v in (c.get("dimensions") or {}).items()},
        "archetype": {"primary": arch.get("primary"), "fit": arch.get("fit"), "secondary": arch.get("secondary"), "fit_2": arch.get("fit_2")},
        "labels": c.get("labels"), "publishable": c.get("publishable"),
        "window": {k: w.get(k) for k in ("sessions", "days", "tasks", "tasks_by_size", "human_turns")},
        "integrity": ev.get("integrity") or {}, "measures": ev.get("measures") or {}, "drivers": ev.get("drivers") or {},
        "stack": ev.get("stack"),
    }


def build(st: dict, version: str) -> dict:
    f, ln = st["fun"], st["lines"]
    word = f["first_word"]
    life = st.get("lifetime") or {}
    return {
        "contract": CONTRACT, "client": f"agent-wrapped/{version}",
        "window": {"from": st["window"]["from"], "to": st["window"]["to"], "active_days": st["window"]["active_days"]},
        "type": {"key": st["type"]["key"] if st["type"]["key"] in TYPE_NAMES else "shapeshifter",
                 "secondary": st["type"].get("secondary"), "near": st["type"].get("near"), "fits": {k: round(v, 2) for k, v in st["type"]["fits"].items()}},
        "badges": st["badges"],
        "agents": [{"key": a["key"] if a["key"] in AGENT_NAMES else "other", "prompts": a["prompts"], "sessions": a["sessions"]}
                   for a in st["agents"]],
        "surfaces": [{"name": s["name"] if s["name"] in SURFACES else "other", "sessions": s["sessions"]} for s in st["surfaces"]],
        "models": [{"name": _model(m["name"]), "replies": m["replies"], "output_tokens": m["output_tokens"]} for m in st["models"]],
        "tokens": {k: int(st["tokens"].get(k, 0)) for k in ("output", "input", "cache_read", "cache_write")},
        "lines": {"added": ln["added"], "removed": ln["removed"], "files": ln["files"],
                  "langs": [{"name": x["name"] if x["name"] in LANG_SET else "Other", "lines": x["lines"]} for x in ln["langs"][:12]]},
        "counts": {"prompts": st["prompts"], "sessions": st["sessions"], "projects": st["projects"], "please": f["please"],
                   "thanks": f["thanks"], "no_not_that": f["no_not_that"], "subagents": f["subagents"], "plans": f["plans"],
                   "clears": f["clears"], "checks": f["checks"], "workflows": f["workflows"], "questions": f["questions"],
                   "shell_runs": f["shell_runs"], "longest_prompt_words": f["longest_words"], "median_prompt_words": f["median_words"]},
        "first_word": {"word": word[0], "count": word[1]} if word and word[0] in COMMON_WORDS else None,
        "top_skill": ({"name": f["top_skill"][0] if f["top_skill"][0] in PUBLIC_SKILLS and not f.get("top_skill_hidden") else "custom", "count": f["top_skill"][1]}
                      if f.get("top_skill") else None),
        "skills_used": f.get("skills_used", 0),
        "hours": st["hours"], "weekdays": st["weekdays"],
        "streak": {"longest": st["streak"]["longest"], "busiest_prompts": st["streak"]["busiest_prompts"],
                   "longest_session_h": st["streak"]["longest_session_h"]},
        "time": {k: (st.get("time") or {}).get(k, 0) for k in ("hours", "per_day", "longest_day_h", "longest_stretch_h")},
        "lifetime": {"first_use": life.get("first_use"), "launches": life.get("launches"), "projects": life.get("projects")} if life else None,
        "pace": pace(st),
        "evaluation": evaluation(st.get("evaluation")),
    }


def pace(st: dict) -> dict:
    """Per-day and per-week rates, agent time and the estimated ranks, so the server can rank people against each other later."""
    p, at, w = st.get("pace") or {}, st.get("agent_time") or {}, st.get("world") or {}
    return {"tokens_per_active_day": p.get("tokens_per_active_day", 0), "lines_per_week": p.get("lines_per_week", 0),
            "claude_value_per_day": p.get("claude_value_per_day", 0), "claude_active_days": p.get("claude_active_days", 0),
            "agent_hours": at.get("hours", 0), "agent_turns": at.get("turns", 0), "median_turn_s": at.get("median_claude_s", 0),
            "longest_turn_s": at.get("longest_claude_s", 0), "usage_top": (w.get("rank") or {}).get("top"),
            "lines_top": (w.get("team") or {}).get("top")}
