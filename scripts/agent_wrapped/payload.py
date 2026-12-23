"""Build the agent-wrapped.v1 upload, check it against the contract on this machine, and say it in plain words."""
from __future__ import annotations

import json
import platform
import re
from datetime import date, datetime, timezone

from . import __version__, quotes
from .allowlists import ALLOW, MODEL_SLUG_RX, OPENERS, TYPES, model_label
from .engine.pp_common import DIMENSIONS, SUBSKILLS
from .scan import LABELS
from .stats import agent_block, badges, clock_and_streaks, collect, coverage, months, prompts_of, year_times

SCHEMA = "agent-wrapped.v1"
MAX_BYTES = 16 * 1024
NAME_RX = re.compile(r"^[\w .'\-]{1,32}$", re.UNICODE)


def _platform() -> str:
    s = platform.system().lower()
    return {"windows": "windows", "darwin": "macos", "linux": "linux"}.get(s, "other")


def _tz_offset() -> int:
    off = datetime.now().astimezone().utcoffset()
    return int(off.total_seconds() // 60) if off else 0


def clean_name(name: str | None) -> str | None:
    name = " ".join((name or "").split())
    return name if name and NAME_RX.match(name) and "@" not in name and "http" not in name.lower() else None


def build(scan_result: dict, chosen: list[str], labels: dict, card: dict, detail: dict, tasks: list[dict],
          persona: dict, display_name: str | None = None, fluency: dict | None = None) -> dict:
    w = scan_result["window"]
    got = {a: scan_result["agents"][a] for a in chosen if a in scan_result["agents"]}
    sessions = [s for a in got for s in got[a]["sessions"]]
    recent_from = w["recent_from"]
    partial = {a for a in got if got[a].get("year_partial")}
    counted, whole_year = year_times(got, w)
    times = sorted(t for a in got for t in counted[a]) if whole_year else []
    recent_times = [ev["t"] for s in sessions for ev in prompts_of(s) if ev.get("t")]
    clock, streaks = clock_and_streaks(times, recent_times)
    starts = [got[a]["coverage_start"] for a in got if a not in partial and got[a].get("coverage_start")] if whole_year else []
    if partial:
        # The partial agent's own 30 days always count, even when the others only start inside them.
        starts.append(w["recent_cutoff"])
    coverage_start = min(starts) if starts else (min(recent_times) if recent_times else None)
    c = collect(sessions, labels)
    work = [t for t in tasks if t["size"] in ("C1", "C2", "C3")]
    year_from = min(recent_from, datetime.fromtimestamp(times[0]).date()) if times else recent_from
    year_from = max(year_from, date(w["year"], 1, 1))
    agents = [agent_block(a, got[a]["sessions"], got[a]["year"], coverage(counted[a], a in partial, w)) for a in got]
    payload = {
        "schema": SCHEMA,
        "client": {"version": __version__, "platform": _platform()},
        "display_name": clean_name(display_name),
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "year": w["year"],
        "tz_offset_minutes": _tz_offset(),
        "windows": {"recent": {"from": recent_from.isoformat(), "to": w["end_day"].isoformat(), "days": (w["end_day"] - recent_from).days + 1},
                    "year": {"from": year_from.isoformat(), "to": w["end_day"].isoformat()}},
        "agents": agents,
        "months": months(w["year"], times or recent_times, coverage_start, w["end_day"], recent_from if partial and whole_year else None),
        "type": {k: persona[k] for k in ("primary", "fit", "secondary", "fit_2", "basis", "measures")},
        "badges": [],
        "models": c["models"],
        "tokens": c["tokens"],
        "code": c["code"],
        "clock": clock,
        "streaks": streaks,
        "sessions": c["sessions"],
        "languages": c["languages"],
        "toolbelt": c["toolbelt"],
        "redirects": c["redirects"],
        "fun": c["fun"],
        "checks": {"checked_share": detail["archetype"]["measures"].get("O"), "batches": sum(t["batches"] for t in work)},
        "integrity": {"confidence": card["integrity"]["confidence"], "sessions": card["window"]["sessions"],
                      "days": card["window"]["days"], "tasks": card["window"]["tasks"]},
        "fluency": fluency,
        "quotes": quotes.load_approved(),
    }
    payload["badges"] = badges(payload)
    if payload["checks"]["checked_share"] is not None:
        payload["checks"]["checked_share"] = round(float(payload["checks"]["checked_share"]), 3)
    return payload


def fluency_block(card: dict) -> dict | None:
    """The private AI-fluency profile, sent only after Sharpen; no public page ever shows it."""
    lv = card.get("level") or {}
    if not lv.get("value"):
        return None
    dims = card["dimensions"]
    return {"level": min(4, int(lv["value"])), "level_name": lv.get("name"),
            "dimensions": {d: dims[d]["score"] for d in DIMENSIONS},
            "subskills": {k: card["subskills"].get(k) for k in SUBSKILLS},
            "confidence": {d: dims[d]["confidence"] for d in DIMENSIONS},
            "labelled_share": round(float(card["labels"].get("model_share_in_tasks") or 0), 3)}


# The contract, checked here too: a bug or an unexpected value stops the upload instead of leaking.
def _int(v, lo=0, hi=10**13):
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _share(v):
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1)


def _date(v):
    try:
        return bool(re.match(r"^\d{4}-\d\d-\d\d$", v)) and date.fromisoformat(v) is not None
    except (TypeError, ValueError):
        return False


def _keys(obj, keys, where, problems):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        problems.append(f"{where}: keys {sorted(obj) if isinstance(obj, dict) else type(obj).__name__} != {sorted(keys)}")
        return False
    return True


def validate(p: dict) -> list[str]:
    bad: list[str] = []
    top = ["schema", "client", "display_name", "generated_at", "year", "tz_offset_minutes", "windows", "agents", "months", "type",
           "badges", "models", "tokens", "code", "clock", "streaks", "sessions", "languages", "toolbelt", "redirects", "fun",
           "checks", "integrity", "fluency", "quotes"]
    if not _keys(p, top, "payload", bad):
        return bad
    if p["schema"] != SCHEMA:
        bad.append("schema")
    if p["display_name"] is not None and clean_name(p["display_name"]) != p["display_name"]:
        bad.append("display_name")
    if not _int(p["year"], 2025, 2030):
        bad.append("year")
    for a in p["agents"]:
        if a.get("agent") not in ALLOW["agents"]:
            bad.append("agents[].agent")
        if any(k not in ALLOW["surfaces"] or not _int(v) for k, v in a.get("surfaces", {}).items()):
            bad.append("agents[].surfaces")
        y = a.get("year") or {}
        if y.get("first_use") is not None and not _date(y["first_use"]):
            bad.append("agents[].year.first_use")
        if y.get("source") not in (None, "history", "sessions", "counters"):
            bad.append("agents[].year.source")
        c = a.get("coverage")
        if c is not None and not (isinstance(c, dict) and set(c) == {"from", "to", "partial"} and _date(c["from"]) and _date(c["to"])
                                  and c["from"] <= c["to"] and isinstance(c["partial"], bool)):
            bad.append("agents[].coverage")
    if not 1 <= len(p["agents"]) <= 5:
        bad.append("agents")
    if len(p["months"]) != 12 or any(m is not None and not _int(m) for m in p["months"]):
        bad.append("months")
    t = p["type"]
    if t["primary"] not in TYPES["types"] or (t["secondary"] is not None and (t["secondary"] not in TYPES["types"] or t["secondary"] == t["primary"])):
        bad.append("type")
    if any(b not in TYPES["badges"] or b == "token_whale" for b in p["badges"]):
        bad.append("badges")
    if len(p["models"]) > 8 or any(not MODEL_SLUG_RX.match(m["model"]) or not _int(m["replies"]) for m in p["models"]):
        bad.append("models")
    if any(v is not None and not _int(v) for v in p["tokens"].values()):
        bad.append("tokens")
    if any(l["language"] not in ALLOW["languages"] for l in p["languages"]) or len(p["languages"]) > 10:
        bad.append("languages")
    if any(c["command"] not in ALLOW["commands"] for c in p["toolbelt"]["commands"]) or len(p["toolbelt"]["commands"]) > 8:
        bad.append("toolbelt.commands")
    if any(c["tool"] not in ALLOW["tools"] for c in p["toolbelt"]["tools"]) or len(p["toolbelt"]["tools"]) > 8:
        bad.append("toolbelt.tools")
    f = p["fun"]
    if f["opener"] is not None and f["opener"]["word"] not in OPENERS:
        bad.append("fun.opener")
    if f["shortest_prompt"] is not None and f["shortest_prompt"]["word"] not in (None, *OPENERS):
        bad.append("fun.shortest_prompt")
    if len(p["clock"]["hours"]) != 24 or len(p["clock"]["weekdays"]) != 7 or sum(p["clock"]["hours"]) != sum(p["clock"]["weekdays"]):
        bad.append("clock")
    if not _share(p["checks"]["checked_share"]) or not _share(p["integrity"]["confidence"]):
        bad.append("checks/integrity")
    for k in ("autonomy", "checked", "planned", "questions"):
        if not _share(t["measures"].get(k)):
            bad.append(f"type.measures.{k}")
    for where, (a, b) in (("windows.recent", (p["windows"]["recent"]["from"], p["windows"]["recent"]["to"])),
                          ("windows.year", (p["windows"]["year"]["from"], p["windows"]["year"]["to"]))):
        if not (_date(a) and _date(b) and a <= b):
            bad.append(where)
    if not isinstance(p["quotes"], list) or len(p["quotes"]) > quotes.MAX_QUOTES or not all(quotes.valid(q) for q in p["quotes"]):
        bad.append("quotes")
    if len(json.dumps(p).encode()) > MAX_BYTES:
        bad.append("size")
    return bad


def _n(x) -> str:
    return f"{x:,}" if isinstance(x, int) else "n/a"


def _big(x) -> str:
    if x is None:
        return "n/a"
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if x >= div:
            return f"{x / div:.1f}{suf}"
    return str(x)


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b %Y')}"


def _covers(a: dict, days: int) -> str:
    """The part of the year an agent counts for: "the last 30 days only" or "3 Jan 2026 to 1 Jun 2026"."""
    c = a["coverage"]
    if c["partial"]:
        return f"the last {days} days only"
    return _day(c["from"]) if c["from"] == c["to"] else f"{_day(c['from'])} to {_day(c['to'])}"


def coverage_note(p: dict) -> str | None:
    """With two or more agents, which part of the year each one's prompts cover, earliest first."""
    covered = sorted((a for a in p["agents"] if a.get("coverage")), key=lambda a: a["coverage"]["from"])
    if len(covered) < 2:
        return None
    return "The year cards count " + "; ".join(f"{LABELS[a['agent']]}: {_covers(a, p['windows']['recent']['days'])}" for a in covered) + "."


def preview(p: dict) -> str:
    """The upload in plain words."""
    w = p["windows"]
    size = len(json.dumps(p, ensure_ascii=False).encode())
    t = p["type"]
    lines = [f"This is everything Agent Wrapped sends (payload.json, {size / 1024:.1f} KB).", ""]
    lines.append(f"- Windows: {_day(w['recent']['from'])} to {_day(w['recent']['to'])} for most cards; "
                 f"{_day(w['year']['from'])} to {_day(w['year']['to'])} for the year cards.")
    for a in p["agents"]:
        surf = ", ".join(f"{ALLOW['surfaces'][k]} {v}" for k, v in a["surfaces"].items() if v)
        lines.append(f"- {LABELS[a['agent']]}: {_n(a['recent']['sessions'])} sessions and {_n(a['recent']['prompts'])} prompts "
                     f"across {a['recent']['active_days']} days" + (f" ({surf})" if surf else "") + ".")
        y = a["year"]
        extra = [f"{label} {_n(y[k])}" for k, label in (("prompts", "prompts this year"), ("launches", "launches"),
                                                         ("projects", "projects opened"), ("queued_messages", "queued messages")) if y.get(k) is not None]
        if y.get("first_use"):
            extra.insert(0, f"first used {_day(y['first_use'])}")
        if extra:
            lines.append(f"  Year: {', '.join(extra)}.")
        if a.get("coverage"):
            lines.append(f"  Counted on the year cards: {_covers(a, w['recent']['days'])}.")
    sec = f", with a streak of {TYPES['types'][t['secondary']]['name']}" if t["secondary"] else ""
    lines.append(f"- Your type: {TYPES['types'][t['primary']]['name']}{sec} (read from {t['basis']}).")
    if p["badges"]:
        lines.append(f"- Badges: {', '.join(TYPES['badges'][b]['label'] for b in p['badges'])}.")
    if p["models"]:
        lines.append("- Models (replies): " + ", ".join(f"{model_label(m['model'])} {_n(m['replies'])}" for m in p["models"]) + ".")
    tk = p["tokens"]
    if tk["output"] is not None:
        lines.append(f"- Tokens: {_big(tk['output'])} written, {_big(tk['input'])} read fresh, {_big(tk['cache_read'])} read from cache, {_big(tk['cache_write'])} written to cache.")
    cd = p["code"]
    lines.append(f"- Code: {_n(cd['lines_added'])} lines added and {_n(cd['lines_removed'])} removed in {_n(cd['files_touched'])} files "
                 f"({_n(cd['edits'])} edits). You typed {_n(cd['words_typed'])} words.")
    if p["languages"]:
        lines.append("- Languages (edits): " + ", ".join(f"{ALLOW['languages'][l['language']]['label']} {_n(l['edits'])}" for l in p["languages"]) + ".")
    peak = max(range(24), key=lambda h: p["clock"]["hours"][h])
    st = p["streaks"]
    lines.append(f"- Clock: prompts per hour and per weekday; peak hour {peak}:00. Longest streak {st['longest']} days, "
                 f"{st['active_days']} active days" + (f", busiest day {st['busiest_day']['date']} with {st['busiest_day']['prompts']} prompts" if st.get("busiest_day") else "") + ".")
    se = p["sessions"]
    if st.get("first_prompt"):
        fp = st["first_prompt"]
        lines.append(f"- First prompt: {_day(fp['date'])} at {fp['minute'] // 60:02d}:{fp['minute'] % 60:02d} (the time only, not the words).")
    if se.get("active_minutes"):
        lines.append(f"- Time with agents: {se['active_minutes'] // 60:,} hours {se['active_minutes'] % 60} min with at least one agent at work.")
    lines.append(f"- Sessions: longest {se['longest_minutes']} min, median {se['median_minutes']} min, up to {se['max_parallel']} agents at once, {_n(se['subagents'])} subagents.")
    tb = p["toolbelt"]
    if tb["commands"]:
        lines.append("- Commands the agent ran: " + ", ".join(f"{c['command']} {_n(c['runs'])}" for c in tb["commands"]) + ".")
    if tb["tools"]:
        lines.append("- Agent tools: " + ", ".join(f"{ALLOW['tools'][c['tool']]} {_n(c['uses'])}" for c in tb["tools"]) +
                     f". Browser checks {_n(tb['browser_checks'])}, MCP calls {_n(tb['mcp_calls'])}, skills {_n(tb['skills'])}.")
    r = p["redirects"]
    lines.append(f"- Redirects: {_n(r['interrupts'])} interrupts, {_n(r['rejections'])} rejected changes, {_n(r['corrections'])} corrections.")
    f = p["fun"]
    fun = [f"{_n(f['please'])} pleases", f"{_n(f['thanks'])} thank-yous"]
    if f["opener"]:
        fun.append(f"favourite first word \"{f['opener']['word']}\" ({_n(f['opener']['count'])})")
    if f["shortest_prompt"]:
        fun.append(f"shortest prompt {f['shortest_prompt']['chars']} character{'s' if f['shortest_prompt']['chars'] != 1 else ''}" + (f" (\"{f['shortest_prompt']['word']}\")" if f["shortest_prompt"]["word"] else ""))
    fun += [f"longest prompt {_n(f['longest_prompt_words'])} words", f"{_n(f['clears'])} /clears", f"{_n(f['plan_mode'])} plans",
            f"{_n(f['projects'])} projects (a count, not names)", f"{_n(f['it_works'])} \"it works\" moments", f"{_n(f['questions'])} questions",
            f"{_n(f.get('absolutely_right'))} \"absolutely right\" replies from the agent", f"{_n(f.get('shouts'))} prompts in capitals"]
    lines.append("- Fun facts: " + ", ".join(fun) + ".")
    if p["checks"]["checked_share"] is not None:
        lines.append(f"- Checking: you tested, built or reviewed after {round(100 * p['checks']['checked_share'])}% of the AI's edit batches.")
    if p["fluency"]:
        lines.append(f"- AI-fluency profile (private, never on a public page): level {p['fluency']['level']} and eight dimension scores.")
    lines.append(f"- Display name: {p['display_name'] or 'none'}.")
    if p["quotes"]:
        lines.append("- Prompts for your page's quote card, word for word:")
        lines += [f"  \u201c{q['text']}\u201d ({q['kind'].replace('_', ' ')})" for q in p["quotes"]]
        lines += ["", "Apart from those quotes, it never sends your prompts, code, file paths, project or repo names, branch names or session ids."]
    else:
        lines += ["", "It never sends your prompts, code, file paths, project or repo names, branch names or session ids."]
    return "\n".join(lines)
