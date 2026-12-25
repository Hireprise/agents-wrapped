"""Read Antigravity CLI conversations from their brain transcripts into Pairprint sessions.

agy keeps model and token data only in undocumented protobuf, so this reader takes prompts, tool calls and times from
brain/<id>/.system_generated/logs/transcript_full.jsonl (or transcript.jsonl) and leaves models and tokens out:
those cards hide for Antigravity rather than show a guess.
"""
from __future__ import annotations

import json
import os
import re
import zlib

from ..engine.pp_common import (INSTRUCTION_FILE_RX, MALFORMED, classify_command, clip, is_internal, is_scratch,
                                is_sensitive, parse_ts, pushes, weakens_command)
from ..engine.pp_edits import note_shell_writes

REQUEST_RX = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)
EDIT_NAMES = {"write_to_file", "replace_file_content", "multi_replace_file_content"}


def root() -> str | None:
    p = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli")
    return p if os.path.isdir(p) else None


def _arg(args: dict, key: str) -> str:
    """agy writes each argument as a JSON string inside JSON, so decode once more when it parses."""
    v = args.get(key)
    if isinstance(v, str):
        try:
            d = json.loads(v)
            return d if isinstance(d, str) else str(d)
        except ValueError:
            return v
    return "" if v is None else str(v)


def _transcript(conv_dir: str) -> str | None:
    logs = os.path.join(conv_dir, ".system_generated", "logs")
    for name in ("transcript_full.jsonl", "transcript.jsonl"):
        p = os.path.join(logs, name)
        if os.path.isfile(p):
            return p
    return None


def read_session(path: str, cid: str, cutoff: float | None) -> dict | None:
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    rows.append(r)
    except OSError:
        return None
    s = {"id": cid, "tool": "antigravity", "file": path, "cwd": "", "entrypoint": "agy", "branch": None, "script": False,
         "events": [], "bad_lines": 0, "integrity": {"out_of_order": 0, "no_request_id": 0, "missing_parent": 0},
         "subagent_starts": [], "duplicate": False, "instruction_file": False, "standing_checks": False,
         "replies": None, "subagent_replies": None, "subagent_spans": []}
    tag = f"{cid[:8]}{zlib.crc32(path.encode()) & 0xffff:04x}"
    last_agent, last_agent_t = "", None
    for i, r in enumerate(rows):
        t = parse_ts(r.get("created_at"))
        if cutoff and t is not None and t < cutoff:
            continue
        typ, src = r.get("type"), r.get("source")
        if typ == "USER_INPUT" and src == "USER_EXPLICIT":
            m = REQUEST_RX.search(str(r.get("content") or ""))
            text = (m.group(1) if m else str(r.get("content") or "")).strip()
            if text and not text.startswith("/"):
                s["events"].append({"k": "human", "t": t, "id": f"{tag}-{i:05d}", "via": "prompt", "text": text, "sel": False,
                                    "open_file": False, "img": 0, "att_file": False, "cmd": None, "mode": None,
                                    "prev_agent": clip(last_agent[-600:], 600),
                                    "since_agent": (t - last_agent_t) if (t and last_agent_t) else None})
            continue
        if typ != "PLANNER_RESPONSE":
            continue
        if r.get("content"):
            last_agent, last_agent_t = str(r["content"]), t
        for tc in r["tool_calls"] if isinstance(r.get("tool_calls"), list) else []:
            if not isinstance(tc, dict):
                continue
            name = str(tc.get("name") or "")
            args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
            ev = {"k": "tool", "t": t, "name": name, "raw_name": name, "add": 0, "rem": 0, "err": False, "by": None, "rejected": False}
            if name == "run_command":
                cmd, cwd = _arg(args, "CommandLine"), _arg(args, "Cwd")
                if cwd and not s["cwd"]:
                    s["cwd"] = cwd
                ev.update({"name": "Bash", "cmd": clip(cmd, 300), "cls": classify_command(cmd, cwd)})
                if pushes(cmd):
                    ev["push"] = True
                if weakens_command(cmd, ev["cls"]):
                    ev["weaken"] = True
                note_shell_writes(ev, cmd, cwd or s["cwd"])
            elif name in EDIT_NAMES:
                p = _arg(args, "TargetFile")
                # agy records no line counts, so the edit counts with its lines unknown and the lines card hides
                ev.update({"name": "Edit", "file": p, "add": 0, "rem": 0, "edit_no_lines": True,
                           "scratch": is_internal(p) or is_scratch(p), "sensitive": is_sensitive(p),
                           "instr": bool(INSTRUCTION_FILE_RX.search(p))})
            s["events"].append(ev)
    times = [ev["t"] for ev in s["events"] if ev.get("t")]
    s["start"] = min(times) if times else None
    s["end"] = max(times) if times else None
    return s


def read_all(cutoff: float | None, year_start: float | None = None) -> dict:
    base = root()
    out = {"found": bool(base), "sessions": [], "whole": [], "year_times": [], "year_sessions": 0, "earliest": None}
    if not base:
        return out
    brain = os.path.join(base, "brain")
    year_sessions = 0
    for cid in os.listdir(brain) if os.path.isdir(brain) else []:
        p = _transcript(os.path.join(brain, cid))
        if not p:
            continue
        try:
            if year_start and os.path.getmtime(p) < min(x for x in (cutoff, year_start) if x):
                continue
        except OSError:
            continue
        try:
            whole = read_session(p, cid, year_start)
        except MALFORMED:
            continue  # a row of an unexpected shape
        if not whole:
            continue
        times = [ev["t"] for ev in whole["events"] if ev.get("k") == "human" and ev.get("t")]
        if times:
            out["whole"].append(whole)
            out["year_times"] += times
            year_sessions += 1
            out["earliest"] = min(times) if out["earliest"] is None else min(out["earliest"], min(times))
        recent = dict(whole, events=[ev for ev in whole["events"] if not (cutoff and ev.get("t") and ev["t"] < cutoff)])
        if any(ev.get("k") == "human" for ev in recent["events"]):
            ts = [ev["t"] for ev in recent["events"] if ev.get("t")]
            recent["start"], recent["end"] = (min(ts), max(ts)) if ts else (None, None)
            out["sessions"].append(recent)
    out["year_times"].sort()
    out["year_sessions"] = year_sessions
    return out
