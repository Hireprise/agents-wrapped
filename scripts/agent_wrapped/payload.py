"""Build the agent-wrapped.v1 upload, check it against the contract on this machine, and say it in plain words."""
from __future__ import annotations

import json
import platform
import re
from datetime import date, datetime, timezone

from . import __version__, quotes
from .allowlists import ALLOW, MODEL_SLUG_RX, OPENERS, TYPES, model_label
from .engine.pp_common import DIMENSIONS, SUBSKILLS
from .engine.pp_profile import LEVEL_NAMES
from .estimate import MARKS, REDIRECTS, WORK, about, estimate
from .scan import LABELS
from .stats import activity, agent_block, badges, clock_and_streaks, collect, months, prompts_of, quirks, totals, year_times

SCHEMA = "agent-wrapped.v1"
MAX_BYTES = 16 * 1024
ROOM = 1024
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
    # An installed agent nobody has typed into this year isn't one of theirs, unless its log can't rule that out.
    got = {a: g for a, g in got.items() if g["sessions"] or g["year_times"] or g.get("year_partial")} or got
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
    agents = [agent_block(a, got[a], w) for a in got]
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
        # The cards above that only count things reach back past the last 30 days where the logs do.
        "totals": totals([s for a in got for s in got[a]["whole"]], labels, got, w),
        "activity": activity(got, w),
        "quirks": quirks(sessions),
    }
    # With no older conversation left there are no totals, and the last 30 days are all that was counted.
    counts = {**(payload["totals"] or c), "agents": agents}
    payload["estimates"] = estimate(got, labels, counts, payload["activity"], w)
    payload["badges"] = badges(payload)
    leave_room(payload)
    if payload["checks"]["checked_share"] is not None:
        payload["checks"]["checked_share"] = round(float(payload["checks"]["checked_share"]), 3)
    return payload


def leave_room(p: dict) -> None:
    """Drop the prompts of each day from an upload that would come near the server's limit, quotes still to be added. The
    page then shows the weekdays instead, which beats no page at all."""
    if p["activity"] and len(json.dumps(p).encode()) > MAX_BYTES - ROOM:
        p["activity"]["daily"] = None


def fluency_block(card: dict) -> dict | None:
    """The private AI-fluency scores, sent on every run; no public page ever shows them. They are read from patterns until
    Sharpen labels turns. None only when no task is big enough to read a level from."""
    lv = card.get("level") or {}
    value = lv.get("value") or lv.get("early")
    if not value:
        return None
    dims, level = card["dimensions"], min(4, int(value))
    return {"level": level, "level_name": LEVEL_NAMES[level],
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


def _counts(obj, where: str, bad: list[str]) -> None:
    """Every number in a block of counts is a whole number in range; its few words are checked beside this."""
    for k, v in obj.items():
        if isinstance(v, dict):
            _counts(v, f"{where}.{k}", bad)
        elif isinstance(v, list):
            for item in v:
                _counts(item if isinstance(item, dict) else {"": item}, f"{where}.{k}", bad)
        elif not (v is None or isinstance(v, (bool, str)) or _int(v)):
            bad.append(f"{where}.{k}")


TOTALS_KEYS = ["from", "to", "at_least", "prompts", "active_days", "models", "tokens", "code", "sessions", "languages", "toolbelt",
               "redirects", "fun"]
ESTIMATE_KEYS = ["from", "to", "counted", "prompts", "saved_prompts", "active_minutes", "subagents", "lines_added", "lines_removed",
                 "files_touched", "words_typed", "output_tokens", "tokens", "redirects", "fun"]
QUIRK_KEYS = ["waiting", "lowercase", "trailing_dots", "chat_switches", "resumed_chats", "one_more", "replies", "reply_seconds", "pushes", "late_pushes",
              "own_prompts", "own_words", "sitting_minutes"]
ACTIVITY_KEYS = ["from", "to", "prompts", "active_days", "daily", "longest_streak", "months", "busiest_day", "first_prompt", "at_least"]


def _span(obj) -> bool:
    return _date(obj.get("from")) and _date(obj.get("to")) and obj["from"] <= obj["to"]


def _check_counted(c: dict, where: str, bad: list[str]) -> None:
    """The blocks the totals repeat from the last 30 days: names from fixed lists only."""
    if len(c["models"]) > 8 or any(not MODEL_SLUG_RX.match(m["model"]) or not _int(m["replies"]) for m in c["models"]):
        bad.append(f"{where}models")
    if any(v is not None and not _int(v) for v in c["tokens"].values()):
        bad.append(f"{where}tokens")
    if any(l["language"] not in ALLOW["languages"] for l in c["languages"]) or len(c["languages"]) > 10:
        bad.append(f"{where}languages")
    if any(x["command"] not in ALLOW["commands"] for x in c["toolbelt"]["commands"]) or len(c["toolbelt"]["commands"]) > 8:
        bad.append(f"{where}toolbelt.commands")
    if any(x["tool"] not in ALLOW["tools"] for x in c["toolbelt"]["tools"]) or len(c["toolbelt"]["tools"]) > 8:
        bad.append(f"{where}toolbelt.tools")
    f = c["fun"]
    if f["opener"] is not None and f["opener"]["word"] not in OPENERS:
        bad.append(f"{where}fun.opener")
    if f["shortest_prompt"] is not None and f["shortest_prompt"]["word"] not in (None, *OPENERS):
        bad.append(f"{where}fun.shortest_prompt")


def _check_history(p: dict, bad: list[str]) -> None:
    """What reaches back past the last 30 days: each agent's conversations and tokens, the totals and the active days."""
    for a in p["agents"]:
        c, u = a.get("conversations"), a.get("usage")
        if c is not None and not (_keys(c, ["from", "to", "partial"], "agents[].conversations", bad) and _span(c) and isinstance(c["partial"], bool)):
            bad.append("agents[].conversations")
        if u is not None and not (_keys(u, ["from", "to", "total", "models", "source"], "agents[].usage", bad) and _span(u)
                                  and _int(u["total"]) and u["source"] in ("stats", "logs") and len(u["models"]) <= 8
                                  and all(set(m) == {"model", "tokens"} and MODEL_SLUG_RX.match(m["model"]) and _int(m["tokens"]) for m in u["models"])):
            bad.append("agents[].usage")
    t, act = p["totals"], p["activity"]
    if t is not None and _keys(t, TOTALS_KEYS, "totals", bad):
        if not _span(t) or not isinstance(t["at_least"], bool):
            bad.append("totals")
        _check_counted(t, "totals.", bad)
        _counts({k: t[k] for k in TOTALS_KEYS[3:]}, "totals", bad)
    if act is not None and _keys(act, ACTIVITY_KEYS, "activity", bad):
        if not (_span(act) and isinstance(act["at_least"], bool) and _date(act["busiest_day"]["date"]) and _date(act["first_prompt"]["date"])
                and len(act["months"]) == 12):
            bad.append("activity")
        daily = act["daily"]  # null when there was no room for it
        if daily is not None and not (isinstance(daily, list) and len(daily) <= 366 and all(n is None or _int(n) for n in daily) and sum(n or 0 for n in daily) == act["prompts"]
                and sum(n != 0 for n in daily) == act["active_days"]):
            bad.append("activity.daily")
        _counts({k: act[k] for k in ACTIVITY_KEYS[2:]}, "activity", bad)


def _check_estimates(p: dict, bad: list[str]) -> None:
    """The year with its missing part filled in: whole numbers only, and one word from the fixed list."""
    e = p["estimates"]
    if e is None or not _keys(e, ESTIMATE_KEYS, "estimates", bad):
        return
    if not (_span(e) and isinstance(e["counted"], bool) and all(_int(e[k]) for k in ESTIMATE_KEYS[3:-2])):
        bad.append("estimates")
    if _keys(e["redirects"], REDIRECTS, "estimates.redirects", bad) and not all(_int(v) for v in e["redirects"].values()):
        bad.append("estimates.redirects")
    f = e["fun"]
    if _keys(f, [*MARKS, *WORK, "opener"], "estimates.fun", bad):
        first = f["opener"]
        if not all(_int(f[k]) for k in MARKS + WORK):
            bad.append("estimates.fun")
        if first is not None and not (set(first) == {"word", "count"} and first["word"] in OPENERS and _int(first["count"])):
            bad.append("estimates.fun.opener")


def _scores(obj, keys, hi):
    return isinstance(obj, dict) and set(obj) == set(keys) and all(
        v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= hi) for v in obj.values())


def _fluency(f) -> bool:
    return (isinstance(f, dict) and set(f) == {"level", "level_name", "dimensions", "subskills", "confidence", "labelled_share"}
            and _int(f["level"], 1, 4) and f["level_name"] == LEVEL_NAMES[f["level"]]
            and _scores(f["dimensions"], DIMENSIONS, 100) and _scores(f["subskills"], SUBSKILLS, 4)
            and isinstance(f["confidence"], dict) and set(f["confidence"]) == set(DIMENSIONS)
            and all(v in (None, "low", "medium", "high") for v in f["confidence"].values())
            and f["labelled_share"] is not None and _share(f["labelled_share"]))


def from_older_build(p: dict) -> bool:
    """A payload.json that an earlier version of this skill left behind: it lacks fields the server now gets."""
    return isinstance(p, dict) and (not {"totals", "activity", "estimates", "quirks"} <= set(p) or "daily" not in (p["activity"] or {"daily": None}) or "own_prompts" not in (p["quirks"] or {"own_prompts": None})
                                    or any(not {"conversations", "usage"} <= set(a) for a in p.get("agents") or []))


def validate(p: dict) -> list[str]:
    bad: list[str] = []
    if from_older_build(p):
        return ["This build was made by an older Agent Wrapped. Run build again."]
    top = ["schema", "client", "display_name", "generated_at", "year", "tz_offset_minutes", "windows", "agents", "months", "type",
           "badges", "models", "tokens", "code", "clock", "streaks", "sessions", "languages", "toolbelt", "redirects", "fun",
           "checks", "integrity", "fluency", "quotes", "totals", "activity", "estimates", "quirks"]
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
    if not 1 <= len(p["agents"]) <= len(ALLOW["agents"]):
        bad.append("agents")
    if len(p["months"]) != 12 or any(m is not None and not _int(m) for m in p["months"]):
        bad.append("months")
    t = p["type"]
    if t["primary"] not in TYPES["types"] or (t["secondary"] is not None and (t["secondary"] not in TYPES["types"] or t["secondary"] == t["primary"])):
        bad.append("type")
    if any(b not in TYPES["badges"] or b == "token_whale" for b in p["badges"]):
        bad.append("badges")
    _check_counted(p, "", bad)
    _check_history(p, bad)
    _check_estimates(p, bad)
    if p["quirks"] is not None and _keys(p["quirks"], QUIRK_KEYS, "quirks", bad):
        bad += [f"quirks.{k}" for k, v in p["quirks"].items() if not (_int(v) or (k == "reply_seconds" and v is None))]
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
    if p["fluency"] is not None and not _fluency(p["fluency"]):
        bad.append("fluency")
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


def _covers(a: dict, p: dict) -> str:
    """The part of the year an agent counts for: "the last 30 days only" or "3 Jan 2026 to 1 Jun 2026"."""
    c, recent = a["coverage"], p["windows"]["recent"]
    if c["partial"] and c["from"] == recent["from"]:
        return f"the last {recent['days']} days only"
    return _day(c["from"]) if c["from"] == c["to"] else f"{_day(c['from'])} to {_day(c['to'])}"


def coverage_note(p: dict) -> str | None:
    """With two or more agents, which part of the year each one was used in, earliest first."""
    covered = sorted((a for a in p["agents"] if a.get("coverage")), key=lambda a: a["coverage"]["from"])
    if len(covered) < 2:
        return None
    return "The page counts " + "; ".join(f"{LABELS[a['agent']]}: {_covers(a, p)}" for a in covered) + "."


def _estimated(p: dict) -> list[str]:
    """For a year with estimates: how much is missing, what fills it, and what still covers the last 30 days only."""
    e, recent = p["estimates"], p["windows"]["recent"]
    gone = [a["agent"] for a in p["agents"] if (a["conversations"] or {}).get("partial")]
    if gone == ["claude-code"]:
        lost = f"Claude Code deletes older conversations, so {e['prompts'] - e['saved_prompts']:,} of the {e['prompts']:,} prompts on record have lost theirs."
    else:
        lost = f"Older conversations are missing for {e['prompts'] - e['saved_prompts']:,} of the {e['prompts']:,} prompts on record."
    what, partial = ["The type"], any((a["coverage"] or {}).get("partial") for a in p["agents"])
    if partial:
        what.append("the agent status")
    if (partial or p["clock"]["window"] == "recent") and sum(p["clock"]["hours"]) >= 100 and p["streaks"]["active_days"] >= 7:  # when the page has a card for it
        what.append("the power hour")
    said = f"{', '.join(what[:-1])} and {what[-1]} are" if what[1:] else f"{what[0]} is"
    return [lost, "Numbers with a ~ include an estimate for those, from each day's prompts and messages and from the conversations that are left.",
            f"{said} read from the last {recent['days']} days."]


def quirks_note(p: dict) -> str | None:
    if p["quirks"] is None:
        return "How you prompt could not be counted from these logs, so the word in your title was picked without it."
    return None


def history_notes(p: dict) -> list[str]:
    """What the logs no longer hold, and which counts reach further back all the same. The page says the same."""
    if p.get("estimates"):
        return _estimated(p)
    recent, out = p["windows"]["recent"], []
    for a in p["agents"]:
        c, u, seen = a["conversations"], a["usage"], a["coverage"]
        if not c or not c["partial"]:
            continue
        name = LABELS[a["agent"]]
        if a["agent"] != "claude-code":
            out.append(f"Some of {name}'s older conversations are missing, so its counts are a minimum.")
            continue
        if (date.fromisoformat(recent["from"]) - date.fromisoformat(c["from"])).days > 31:
            out.append(f"{name} deletes older conversations. Those still here go back to {_day(c['from'])}, so its hours, lines and small counts are a minimum.")
        else:
            how = "mostly" if c["from"] < recent["from"] else "only"
            out.append(f"{name} deletes older conversations, so its hours, lines and small counts are {how} from the last {recent['days']} days.")
        longer = [(what, _day(x["from"])) for what, x in (("tokens and models", u if u and u["source"] == "stats" else None), ("active days", seen))
                  if x and x["from"] < recent["from"]]
        if longer:
            out.append("Its " + " and its ".join(f"{what} {'go back ' if i == 0 else ''}to {since}" for i, (what, since) in enumerate(longer)) + ".")
        if not u or u["source"] != "stats":
            out.append(f"{name} saves older token counts only when you open the Stats tab in /usage, and there were none it could use.")
        else:
            out.append(f"The older token counts are {name}'s own, and versions before 2.1.354 could save them too high.")
    return out


def preview(p: dict) -> str:
    """The upload in plain words."""
    w = p["windows"]
    size = len(json.dumps(p, ensure_ascii=False).encode())
    t = p["type"]
    lines = [f"This is everything Agent Wrapped sends (payload.json, {size / 1024:.1f} KB).", ""]
    lines.append(f"- Windows: {_day(w['recent']['from'])} to {_day(w['recent']['to'])} for your type and how you work; "
                 f"{_day(w['year']['from'])} to {_day(w['year']['to'])} for the year cards.")
    act, tot = p.get("activity"), p.get("totals")
    if act:
        more = "at least " if act["at_least"] else ""
        lines.append(f"- Active days, {_day(act['from'])} to {_day(act['to'])}: {more}{_n(act['active_days'])}, with {_n(act['prompts'])} prompts, a longest "
                     f"streak of {act['longest_streak']} days{', how many prompts on each day' if act.get('daily') else ''} and how many days in each month.")
    if tot:
        more = "at least " if tot["at_least"] else ""
        cd, se, tf = tot["code"], tot["sessions"], tot["fun"]
        lines.append(f"- Every conversation still on this computer, {_day(tot['from'])} to {_day(tot['to'])}: {more}{se['active_minutes'] // 60:,} hours with an agent at "
                     f"work, {_n(cd['lines_added'])} lines added in {_n(cd['files_touched'])} files, {_n(tf['please'])} pleases, and the same other counts as "
                     "the last 30 days below.")
    est = p.get("estimates")
    if est:
        measured = tot or p
        hours = about(est["active_minutes"] // 60, measured["sessions"]["active_minutes"] // 60)
        lines.append(f"- The same for the whole time, {_day(est['from'])} to {_day(est['to'])}, with an estimate for the {est['prompts'] - est['saved_prompts']:,} prompts "
                     f"whose conversation is gone: about {hours:,} hours, {about(est['lines_added'], measured['code']['lines_added']):,} lines in "
                     f"{about(est['files_touched'], measured['code']['files_touched']):,} files and {_big(about(est['tokens'], sum((a['usage'] or {}).get('total', 0) for a in p['agents']))).replace('.0', '')} "
                     f"tokens, {_n(est['fun']['please'])} pleases{' (counted in the prompt log)' if est['counted'] else ''} and the other small counts.")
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
            lines.append(f"  Counted: {_covers(a, p)}.")
        if a.get("usage"):
            u = a["usage"]
            lines.append(f"  Tokens since {_day(u['from'])}: {_big(u['total'])} (" + ", ".join(f"{model_label(m['model'])} {_big(m['tokens'])}" for m in u["models"]) + ").")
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
    q = p.get("quirks")
    if q:
        pace = f", half of your {_n(q['replies'])} replies within {q['reply_seconds']} seconds" if q["reply_seconds"] is not None else ""
        lines.append(f"- How you prompt, for the word in your title: {_n(q['waiting'])} messages sent while the agent was still working, {_n(q['lowercase'])} without a "
                     f"capital letter, {_n(q['trailing_dots'])} ending in dots, {_n(q['one_more'])} starting with \"also\" or \"one more\", {_n(q['chat_switches'])} sent to another chat "
                     f"than the last, {_n(q['resumed_chats'])} chats picked up again on another day{pace}, {_n(q['pushes'])} git pushes, {_n(q['late_pushes'])} of them late at night, "
                     f"{_n(q['own_words'])} words in the {_n(q['own_prompts'])} prompts whose pastes can be told apart, and a longest sitting of {_n(q['sitting_minutes'])} minutes.")
    if p["checks"]["checked_share"] is not None:
        lines.append(f"- Checking: you tested, built or reviewed after {round(100 * p['checks']['checked_share'])}% of the AI's edit batches.")
    if p["fluency"]:
        fl = p["fluency"]
        lines.append(f"- AI-fluency scores (private, never shown on your page): level {fl['level']} of 4, {fl['level_name']}; "
                     + ", ".join(f"{d} {'n/a' if v is None else round(v)}" for d, v in fl["dimensions"].items())
                     + (" (out of 100, a rough read from patterns)." if not fl["labelled_share"] else " (out of 100)."))
    lines.append(f"- Display name: {p['display_name'] or 'none'}.")
    if p["quotes"]:
        lines.append("- Prompts for your page's quote card, word for word:")
        lines += [f"  \u201c{q['text']}\u201d ({q['kind'].replace('_', ' ')})" for q in p["quotes"]]
        lines += ["", "Apart from those quotes, it never sends your prompts, code, file paths, project or repo names, branch names or session ids."]
    else:
        lines += ["", "It never sends your prompts, code, file paths, project or repo names, branch names or session ids."]
    return "\n".join(lines)
