"""Read Cursor's agent chats from its state.vscdb into Pairprint sessions.

Cursor's store is undocumented and its updates have changed it before, so every field is read defensively and a
missing one hides a card rather than breaking the run. The database is copied with its WAL and opened read-only,
so a running Cursor is never touched.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import zlib

from ..engine.pp_codex import _patch_stats
from ..engine.pp_common import (INSTRUCTION_FILE_RX, MALFORMED, classify_command, clip, count, is_internal, is_scratch,
                                is_sensitive, parse_ts, patch_counts, weakens, pushes, weakens_command)
from ..engine.pp_edits import line_change, note_shell_writes

MAX_COMPOSERS = 5000
MAX_BUBBLES = 200_000
EDIT_NAMES = {"edit_file", "edit_file_v2", "search_replace", "write", "write_file", "write_file_v2", "MultiEdit", "apply_patch"}
PATH_KEYS = ("target_file", "file_path", "relative_workspace_path", "relativeWorkspacePath", "targetFile", "path")
SHELL_NAMES = {"run_terminal_cmd", "run_terminal_command_v2"}


def find_db() -> str | None:
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        cands = [os.path.join(base, "Cursor", "User", "globalStorage", "state.vscdb")]
    elif sys.platform == "darwin":
        cands = [os.path.join(home, "Library", "Application Support", "Cursor", "User", "globalStorage", "state.vscdb")]
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
        cands = [os.path.join(base, "Cursor", "User", "globalStorage", "state.vscdb")]
    return next((p for p in cands if os.path.isfile(p)), None)


def _json(v):
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v.decode("utf-8", "replace") if isinstance(v, (bytes, bytearray)) else v)
    except (ValueError, TypeError):
        return None


def _lines(s) -> list[str]:
    return str(s).splitlines() if s else []


def _edit_size(args: dict):
    """Lines added and removed by what the call asked for, read from whichever fields this version of Cursor wrote."""
    if args.get("new_string") or args.get("old_string"):
        added, removed = _lines(args.get("new_string")), _lines(args.get("old_string"))
        return len(added), len(removed), added, removed
    if isinstance(args.get("edits"), list):
        added = [ln for e in args["edits"] if isinstance(e, dict) for ln in _lines(e.get("new_string"))]
        removed = [ln for e in args["edits"] if isinstance(e, dict) for ln in _lines(e.get("old_string"))]
        return len(added), len(removed), added, removed
    # edit_file sends the new code with "... existing code ..." markers for the parts it keeps.
    code = str(args.get("patch") or args.get("input") or args.get("code_edit") or args.get("contents") or args.get("content")
               or args.get("streamingContent") or "")
    if "*** Begin Patch" in code:
        added, removed, to_existing, _files = _patch_stats(code)
        return len(added), len(removed), to_existing, removed
    if code.lstrip().startswith("@@"):
        return patch_counts(code.splitlines())
    lines = [ln for ln in code.splitlines() if "... existing code ..." not in ln]
    return (len(lines) if code else 0), 0, [], []


def _bubble_time(b: dict) -> float | None:
    timing = b.get("timingInfo") if isinstance(b.get("timingInfo"), dict) else {}
    return parse_ts(b.get("createdAt") or timing.get("clientStartTime"))


def _saved_change(result, content):
    """The exact change, from the copies of the file Cursor's newer edits keep before and after; None when they are gone."""
    after = content(result.get("afterContentId")) if isinstance(result, dict) else None
    if after is None:
        return None
    before = content(result.get("beforeContentId"))
    return None if before is None and result.get("beforeContentId") else line_change(before or "", after)


def _session(composer: dict, bubbles: list[dict], db_path: str, cutoff: float | None, content=lambda _key: None,
             end: float | None = None) -> dict:
    cid = str(composer.get("composerId") or "cursor")
    s = {"id": cid, "tool": "cursor", "file": db_path, "cwd": "", "entrypoint": "cursor", "branch": None, "script": False,
         "events": [], "bad_lines": 0, "integrity": {"out_of_order": 0, "no_request_id": 0, "missing_parent": 0},
         "subagent_starts": [], "duplicate": False, "instruction_file": False, "standing_checks": False}
    tag = f"{cid[:8]}{zlib.crc32((db_path + cid).encode()) & 0xffff:04x}"
    last_t = parse_ts(composer.get("createdAt"))
    last_agent, last_agent_t = "", None
    cfg = composer.get("modelConfig") if isinstance(composer.get("modelConfig"), dict) else {}
    models: dict[str, int] = {}
    tok = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for i, b in enumerate(bubbles):
        t = _bubble_time(b) or last_t
        last_t = t
        if t is not None and ((cutoff and t < cutoff) or (end and t >= end)):
            continue
        if b.get("type") == 1:
            text = str(b.get("text") or "").strip()
            if text:
                s["events"].append({"k": "human", "t": t, "id": f"{tag}-{i:05d}", "via": "prompt", "text": text, "sel": False,
                                    "open_file": False, "img": len(b.get("images") or []), "att_file": False, "cmd": None,
                                    "mode": None, "prev_agent": clip(last_agent[-600:], 600),
                                    "since_agent": (t - last_agent_t) if (t and last_agent_t) else None})
            continue
        if b.get("type") != 2:
            continue
        info = b.get("modelInfo") if isinstance(b.get("modelInfo"), dict) else {}
        model = str(info.get("modelName") or b.get("model") or cfg.get("modelName") or "")
        if b.get("text"):
            last_agent, last_agent_t = str(b["text"]), t
            if model:
                models[model] = models.get(model, 0) + 1
        tc = b.get("tokenCount") if isinstance(b.get("tokenCount"), dict) else {}
        tok["input"] += count(tc.get("inputTokens"))
        tok["output"] += count(tc.get("outputTokens"))
        tool = b.get("toolFormerData") if isinstance(b.get("toolFormerData"), dict) else None
        if not tool or not tool.get("name"):
            continue
        name = str(tool["name"])
        args = {k: v for part in (_json(tool.get("params")), _json(tool.get("rawArgs"))) if isinstance(part, dict) for k, v in part.items()}
        decision = tool.get("userDecision")
        rejected = decision == "rejected" or tool.get("status") == "rejected"
        ev = {"k": "tool", "t": t, "name": name, "add": 0, "rem": 0, "err": tool.get("status") == "error",
              "by": "person" if rejected or decision == "accepted" else None, "rejected": rejected}
        if name in EDIT_NAMES:
            p = str(next((args[k] for k in PATH_KEYS if args.get(k)), ""))
            exact = _saved_change(_json(tool.get("result")), content)
            add, rem, added, removed = exact or _edit_size(args)
            ev.update({"name": "Edit", "file": p, "add": add, "rem": rem, "scratch": is_internal(p) or is_scratch(p),
                       "sensitive": is_sensitive(p), "instr": bool(INSTRUCTION_FILE_RX.search(p)), "weaken": weakens(added, removed),
                       "raw_name": name, "edit_no_lines": exact is None and not (add or rem)})
        elif name in SHELL_NAMES:
            cmd = str(args.get("command") or "")
            result = _json(tool.get("result")) or {}
            code = result.get("exitCode", result.get("exit_code")) if isinstance(result, dict) else None
            ev.update({"name": "Bash", "cmd": clip(cmd, 300), "cls": classify_command(cmd, ""), "raw_name": name,
                       "err": ev["err"] or (code is not None and str(code) not in ("0", ""))})
            if pushes(cmd):
                ev["push"] = True
            if weakens_command(cmd, ev["cls"]):
                ev["weaken"] = True
            note_shell_writes(ev, cmd)
        s["events"].append(ev)
    times = [ev["t"] for ev in s["events"] if ev.get("t")]
    s["start"] = min(times) if times else None
    s["end"] = max(times) if times else None
    s["replies"] = {"models": models, "tokens": tok}
    return s


def read_all(cutoff: float | None, year_start: float | None = None, db_path: str | None = None, end: float | None = None) -> dict:
    """{found, sessions (from cutoff), whole (the same chats from year_start), year_times (prompt times from year_start),
    skipped (a reason or None), incomplete (whether chats were left out)}."""
    db_path = db_path or find_db()
    out = {"found": bool(db_path), "sessions": [], "whole": [], "year_times": [], "skipped": None, "incomplete": False, "path": db_path}
    if not db_path:
        return out
    tmp = tempfile.mkdtemp(prefix="agent-wrapped-cursor-")
    try:
        copy = os.path.join(tmp, "state.vscdb")
        shutil.copy2(db_path, copy)
        for suffix in ("-wal", "-shm"):
            if os.path.isfile(db_path + suffix):
                shutil.copy2(db_path + suffix, copy + suffix)
        con = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
    except (OSError, sqlite3.Error):
        shutil.rmtree(tmp, ignore_errors=True)
        out["skipped"] = "Cursor's history could not be copied. Quit Cursor and run this again to include it."
        return out

    def content(key) -> str | None:
        row = con.execute("SELECT value FROM cursorDiskKV WHERE key = ?", (key,)).fetchone() if key else None
        raw = row[0] if row else None
        return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw

    earliest = min(x for x in (cutoff, year_start) if x) if (cutoff or year_start) else None
    try:
        rows = con.execute("SELECT key, value FROM cursorDiskKV WHERE key LIKE 'composerData:%'").fetchall()
        composers = []
        for _k, v in rows:
            c = _json(v)
            if not isinstance(c, dict):
                continue
            updated = parse_ts(c.get("lastUpdatedAt") or c.get("createdAt")) or 0
            if earliest and updated < earliest:
                continue
            composers.append((updated, c))
        composers.sort(key=lambda x: -x[0])
        total = 0
        for n, (_u, c) in enumerate(composers):
            if n >= MAX_COMPOSERS or total >= MAX_BUBBLES:
                out["incomplete"] = True
                out["skipped"] = "Cursor's oldest chats this year were left out, since there are too many to read."
                break
            cid = str(c.get("composerId") or "")
            conv = c.get("conversation") if isinstance(c.get("conversation"), list) else []
            if not conv:
                heads = c.get("fullConversationHeadersOnly")
                for h in heads if isinstance(heads, list) else []:
                    if not isinstance(h, dict):
                        continue
                    r = con.execute("SELECT value FROM cursorDiskKV WHERE key = ?", (f"bubbleId:{cid}:{h.get('bubbleId')}",)).fetchone()
                    b = _json(r[0]) if r else None
                    if isinstance(b, dict):
                        conv.append(b)
            conv = [b for b in conv if isinstance(b, dict)]
            total += len(conv)
            for b in conv:
                if b.get("type") == 1 and str(b.get("text") or "").strip():
                    t = _bubble_time(b)
                    if t and (not year_start or t >= year_start):
                        out["year_times"].append(t)
            for name, start in (("sessions", cutoff), ("whole", year_start)):
                try:
                    s = _session(c, conv, db_path, start, content, end)
                except MALFORMED:
                    continue  # a row of an unexpected shape
                if any(ev.get("k") == "human" for ev in s["events"]):
                    out[name].append(s)
    except sqlite3.Error:
        out["incomplete"] = True
        out["skipped"] = "This version of Cursor stores its history in a way Agent Wrapped can't read yet."
    finally:
        con.close()
        shutil.rmtree(tmp, ignore_errors=True)
    out["year_times"].sort()
    return out
