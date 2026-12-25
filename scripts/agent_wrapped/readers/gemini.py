"""Read Gemini CLI chats (~/.gemini/tmp/<project>/chats/session-*.jsonl) into Pairprint sessions.

Since v0.39 a session is append-only JSONL where a message is written again each time it changes, so the last
record per id wins; before that it was one JSON document. logs.json (every line typed, never pruned) carries the year.
"""
from __future__ import annotations

import json
import os
import re
import zlib

from ..engine.pp_common import (INSTRUCTION_FILE_RX, MALFORMED, classify_command, clip, count, is_internal, is_scratch,
                                is_sensitive, parse_ts, runs, pushes, weakens_command)
from ..engine.pp_edits import line_change, note_shell_writes

IGNORED_PREFIXES = ("/", "?", "<session_context>", "<hook_context>")
INTERRUPTED = "[The previous response was interrupted"
HOOK_RX = re.compile(r"<hook_context>.*?</hook_context>", re.S)


def roots() -> list[str]:
    home = os.environ.get("GEMINI_CLI_HOME") or os.path.expanduser("~")
    cands = [os.path.join(home, ".gemini", "tmp"), os.path.join(os.path.expanduser("~"), ".cache", ".gemini", "tmp")]
    return [c for c in dict.fromkeys(cands) if os.path.isdir(c)]


def _text(content) -> str:
    if isinstance(content, str):
        return content
    parts = content if isinstance(content, list) else [content] if isinstance(content, dict) else []
    out = []
    for p in parts:
        if isinstance(p, str):
            out.append(p)
        elif isinstance(p, dict) and p.get("text") and not p.get("thought"):
            out.append(str(p["text"]))
    return "\n".join(out)


def _has_function_response(content) -> bool:
    parts = content if isinstance(content, list) else [content]
    return any(isinstance(p, dict) and "functionResponse" in p for p in parts)


def load_conversation(path: str) -> dict | None:
    """Replay a session file the way the CLI's loader does: rewinds, patches, metadata and last-write-wins messages."""
    meta: dict = {}
    messages: dict[str, dict] = {}
    order: list[str] = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
    except OSError:
        return None
    if path.endswith(".json"):
        try:
            doc = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(doc, dict):
            return None
        msgs = [m for m in doc.get("messages") or [] if isinstance(m, dict)]
        return {**{k: v for k, v in doc.items() if k != "messages"}, "messages": msgs}
    for line in raw.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict):
            continue
        if isinstance(r.get("$rewindTo"), str):
            rid = r["$rewindTo"]
            if rid in order:
                cut = order.index(rid)
                for gone in order[cut:]:
                    messages.pop(gone, None)
                order = order[:cut]
            else:
                messages, order = {}, []
        elif isinstance(r.get("$patch"), dict):
            pt = r["$patch"]
            for upd in [pt] + [u for u in pt.get("updates") or [] if isinstance(u, dict)]:
                m = messages.get(upd.get("id")) if upd.get("id") else None
                if m is None:
                    continue
                if "content" in upd:
                    m["content"] = upd["content"]
                for tcp in upd.get("toolCalls") or []:
                    for tc in m.get("toolCalls") or []:
                        if isinstance(tcp, dict) and tc.get("id") == tcp.get("id") and "result" in tcp:
                            tc["result"] = tcp["result"]
            for rid in pt.get("removeIds") or []:
                messages.pop(rid, None)
                order = [o for o in order if o != rid]
            if isinstance(pt.get("orderIds"), list):
                order = [o for o in pt["orderIds"] if o in messages] + [o for o in order if o not in pt["orderIds"]]
        elif isinstance(r.get("id"), str):
            if r["id"] not in messages:
                order.append(r["id"])
            messages[r["id"]] = r
        elif isinstance(r.get("$set"), dict):
            st = r["$set"]
            if isinstance(st.get("messages"), list):
                messages = {m["id"]: m for m in st["messages"] if isinstance(m, dict) and isinstance(m.get("id"), str)}
                order = list(messages)
            meta.update({k: v for k, v in st.items() if k != "messages"})
        elif r.get("sessionId") and "projectHash" in r:
            meta.update(r)
    return {**meta, "messages": [messages[o] for o in order if o in messages]}


def _project_root(chats_dir: str) -> str:
    """The project folder, kept on this machine only to find its instruction files and count projects."""
    p = os.path.join(os.path.dirname(chats_dir), ".project_root")
    try:
        with open(p, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _tool_event(tc: dict, t, cwd: str) -> dict:
    name = str(tc.get("name") or "")
    args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
    status = tc.get("status")
    ev = {"k": "tool", "t": parse_ts(tc.get("timestamp")) or t, "name": name, "raw_name": name, "add": 0, "rem": 0,
          "err": status == "error", "by": "person" if status == "cancelled" else None, "rejected": status == "cancelled"}
    if name == "run_shell_command":
        cmd = str(args.get("command") or "")
        ev.update({"name": "Bash", "cmd": clip(cmd, 300), "cls": classify_command(cmd, cwd)})
        if pushes(cmd):
            ev["push"] = True
        if weakens_command(cmd, ev["cls"]):
            ev["weaken"] = True
        note_shell_writes(ev, cmd, cwd)
    elif name in ("replace", "write_file", "edit", "smart_edit"):
        path = str(args.get("file_path") or args.get("absolute_path") or "")
        rd = tc.get("resultDisplay") if isinstance(tc.get("resultDisplay"), dict) else {}
        stat = rd.get("diffStat") if isinstance(rd.get("diffStat"), dict) else {}
        add, rem = count(stat.get("model_added_lines")), count(stat.get("model_removed_lines"))
        if not stat:
            add, rem, _, _ = line_change(str(args.get("old_string") or ""), str(args.get("content") or args.get("new_string") or ""))
        ev.update({"name": "Write" if name == "write_file" else "Edit", "file": path, "add": add, "rem": rem,
                   "edit_no_lines": not stat and not (add or rem),
                   "scratch": is_internal(path) or is_scratch(path), "sensitive": is_sensitive(path),
                   "instr": bool(INSTRUCTION_FILE_RX.search(path))})
        if count(stat.get("user_added_lines")) + count(stat.get("user_removed_lines")):
            ev["user_mod"] = True
    elif name == "invoke_agent":
        ev.update({"name": "Agent", "parallel": True})
    elif name in ("exit_plan_mode",):
        ev.update({"name": "ExitPlanMode", "plan": True})
    return ev


def _replies(msgs: list[dict], cutoff: float | None, end: float | None = None) -> dict:
    models: dict[str, int] = {}
    tok = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for m in msgs:
        if m.get("type") != "gemini":
            continue
        t = parse_ts(m.get("timestamp"))
        if t and ((cutoff and t < cutoff) or (end and t >= end)):
            continue
        if m.get("model"):
            models[str(m["model"])] = models.get(str(m["model"]), 0) + 1
        k = m.get("tokens") if isinstance(m.get("tokens"), dict) else {}
        cached = count(k.get("cached"))
        tok["input"] += max(0, count(k.get("input")) - cached)
        tok["cache_read"] += cached
        tok["output"] += count(k.get("output")) + count(k.get("thoughts"))
    return {"models": models, "tokens": tok}


def read_session(path: str, cutoff: float | None, end: float | None = None) -> dict | None:
    conv = load_conversation(path)
    if not conv or conv.get("kind") == "subagent":
        return None
    sid = str(conv.get("sessionId") or os.path.basename(path))
    chats = os.path.dirname(path)
    cwd = _project_root(chats)
    s = {"id": sid, "tool": "gemini-cli", "file": path, "cwd": cwd, "entrypoint": "gemini-cli", "branch": None, "script": False,
         "events": [], "bad_lines": 0, "integrity": {"out_of_order": 0, "no_request_id": 0, "missing_parent": 0},
         "subagent_starts": [], "duplicate": False, "instruction_file": False, "standing_checks": False}
    tag = f"{sid[:8]}{zlib.crc32(path.encode()) & 0xffff:04x}"
    last_agent, last_agent_t = "", None
    for i, m in enumerate(conv["messages"]):
        t = parse_ts(m.get("timestamp"))
        if t is not None and ((cutoff and t < cutoff) or (end and t >= end)):
            continue
        typ = m.get("type")
        if typ == "user":
            content = m.get("displayContent") if m.get("displayContent") is not None else m.get("content")
            if _has_function_response(m.get("content")):
                continue
            text = HOOK_RX.sub("", _text(content)).strip()
            if not text or text.startswith(IGNORED_PREFIXES) or text == "Please continue.":
                continue
            s["events"].append({"k": "human", "t": t, "id": f"{tag}-{i:05d}", "via": "prompt", "text": text, "sel": False,
                                "open_file": False, "img": 0, "att_file": False, "cmd": None, "mode": None,
                                "prev_agent": clip(last_agent[-600:], 600),
                                "since_agent": (t - last_agent_t) if (t and last_agent_t) else None})
        elif typ == "gemini":
            text = _text(m.get("content"))
            if text.startswith(INTERRUPTED):
                s["events"].append({"k": "interrupt", "t": t})
                continue
            if text:
                last_agent, last_agent_t = text, t
            for tc in m.get("toolCalls") or []:
                if isinstance(tc, dict):
                    s["events"].append(_tool_event(tc, t, cwd))
    s["replies"] = _replies(conv["messages"], cutoff, end)
    sub_dir = os.path.join(chats, sid)
    subs = {"models": {}, "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}}
    spans = []
    if os.path.isdir(sub_dir):
        for f in os.listdir(sub_dir):
            if not f.endswith((".jsonl", ".json")):
                continue
            sc = load_conversation(os.path.join(sub_dir, f))
            if not sc:
                continue
            r = _replies(sc["messages"], cutoff, end)
            for k, v in r["models"].items():
                subs["models"][k] = subs["models"].get(k, 0) + v
            for k, v in r["tokens"].items():
                subs["tokens"][k] += v
            ts = [parse_ts(m.get("timestamp")) for m in sc["messages"]]
            ts = [x for x in ts if x and not (cutoff and x < cutoff) and not (end and x >= end)]
            if ts:
                spans += runs(ts)
                s["subagent_starts"].append(min(ts))
    s["subagent_replies"] = subs
    s["subagent_spans"] = spans
    times = [ev["t"] for ev in s["events"] if ev.get("t")]
    s["start"] = min(times) if times else None
    s["end"] = max(times) if times else None
    return s


def read_all(cutoff: float | None, year_start: float | None = None, end: float | None = None) -> dict:
    """{found, sessions (from cutoff), whole (the same chats from year_start), year_times (prompt times from year_start,
    from logs.json), earliest}."""
    out = {"found": False, "sessions": [], "whole": [], "year_times": [], "year_sessions": 0, "earliest": None}
    year_sessions = set()
    for root in roots():
        out["found"] = True
        for proj in os.listdir(root):
            pdir = os.path.join(root, proj)
            chats = os.path.join(pdir, "chats")
            if os.path.isdir(chats):
                for f in os.listdir(chats):
                    p = os.path.join(chats, f)
                    if not (f.startswith("session-") and f.endswith((".jsonl", ".json"))):
                        continue
                    # a resumed legacy session is migrated to .jsonl; read only the newer copy
                    if f.endswith(".json") and os.path.isfile(p + "l"):
                        continue
                    try:
                        changed = os.path.getmtime(p)
                    except OSError:
                        continue
                    for name, start in (("sessions", cutoff), ("whole", year_start)):
                        try:
                            s = None if start and changed < start else read_session(p, start, end)
                        except MALFORMED:
                            s = None  # a row of an unexpected shape
                        if s and any(ev.get("k") == "human" for ev in s["events"]):
                            out[name].append(s)
            logs = os.path.join(pdir, "logs.json")
            if os.path.isfile(logs):
                try:
                    with open(logs, encoding="utf-8", errors="replace") as fh:
                        rows = json.load(fh)
                except (OSError, ValueError):
                    rows = []
                for r in rows if isinstance(rows, list) else []:
                    if not isinstance(r, dict) or r.get("type") != "user":
                        continue
                    msg = str(r.get("message") or "").strip()
                    t = parse_ts(r.get("timestamp"))
                    if not t or not msg or msg.startswith(("/", "?", "!")):
                        continue
                    out["earliest"] = t if out["earliest"] is None else min(out["earliest"], t)
                    if not year_start or t >= year_start:
                        out["year_times"].append(t)
                        year_sessions.add(str(r.get("sessionId")))
    out["year_times"].sort()
    out["year_sessions"] = len(year_sessions)
    return out
