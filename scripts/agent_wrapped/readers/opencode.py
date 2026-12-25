"""Read OpenCode's sessions from its SQLite database into sessions the engine can score.

Checked against real databases from versions 1.4.9 and 1.19.6, which keep messages and their parts the same way. The
database is copied with its WAL before it is opened, so a running OpenCode is never touched. A slash command is saved as
the text it stands for, with nothing to tell it apart, so it counts as a prompt.
"""
from __future__ import annotations

import contextlib
import glob
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zlib

from ..engine.pp_claude import ABSOLUTELY_RIGHT_RX, add_subagent_edits, instruction_file
from ..engine.pp_common import (INSTRUCTION_FILE_RX, UI_CHECK_TOOL_RX, classify_command, clip, is_internal, is_scratch,
                                is_sensitive, parse_ts, patch_counts, runs, weakens, weakens_command)
from ..engine.pp_edits import line_change, note_shell_writes

REJECTED = "The user rejected permission to use this specific tool call"
FEEDBACK = "with the following feedback:"
OWN_COMMAND = "The following tool was executed by the user"  # a command the person ran themselves with !
OWN_TOOLS_WITH_UNDERSCORE = {"apply_patch", "plan_enter", "plan_exit"}
TOKEN_KEYS = ("input", "output", "cache_read", "cache_write")
NUMBERED_LINE_RX = re.compile(r"^\d+(?:: ?|\| ?)(.*)$")


def find_dbs() -> list[str]:
    """OpenCode's databases: one for the usual releases, and one more for each other release channel in use."""
    base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"), "opencode")
    named = os.environ.get("OPENCODE_DB")
    if named:
        paths = [named if os.path.isabs(named) else os.path.join(base, named)]
    else:
        paths = sorted(glob.glob(os.path.join(glob.escape(base), "opencode*.db")))
    return [p for p in paths if os.path.isfile(p)]


@contextlib.contextmanager
def _open_copy(db_path: str):
    tmp = tempfile.mkdtemp(prefix="agent-wrapped-opencode-")
    try:
        copy = os.path.join(tmp, "opencode.db")
        for suffix in ("", "-wal"):
            if os.path.isfile(db_path + suffix):
                shutil.copy2(db_path + suffix, copy + suffix)
        with contextlib.closing(sqlite3.connect(copy)) as con:
            con.row_factory = sqlite3.Row
            yield con
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _json(v) -> dict:
    try:
        d = json.loads(v) if isinstance(v, (str, bytes)) else v
    except ValueError:
        d = None
    return d if isinstance(d, dict) else {}


def _dict(d: dict, key: str) -> dict:
    v = d.get(key)
    return v if isinstance(v, dict) else {}


def _is_script(row: dict) -> bool:
    """`opencode run` can't answer questions or leave plan mode, and it saves those rules with the session."""
    try:
        rules = json.loads(row.get("permission") or "[]")
    except ValueError:
        return False
    denied = {r.get("permission") for r in rules if isinstance(r, dict) and r.get("action") == "deny"} if isinstance(rules, list) else set()
    return {"question", "plan_exit"} <= denied


def _created(d: dict) -> float | None:
    return parse_ts(_dict(d, "time").get("created"))


def _typed(parts: list[dict]) -> str:
    """What the person typed: OpenCode adds its own reminders and file contents to a prompt as synthetic parts."""
    return "\n".join(str(p.get("text") or "") for p in parts if p.get("type") == "text" and not p.get("synthetic") and not p.get("ignored")).strip()


def _follow(p: dict, known: dict[str, str]) -> None:
    """Keep each file's latest text, so a write over a file counts only the lines it changed. OpenCode reads a file first."""
    state = _dict(p, "state")
    inp, path = _dict(state, "input"), str(_dict(state, "input").get("filePath") or "")
    if state.get("status") != "completed" or not path:
        return
    if p.get("tool") == "write":
        known[path] = str(inp.get("content") or "")
    elif p.get("tool") == "read" and not inp.get("offset") and not _dict(state, "metadata").get("truncated"):
        known[path] = "\n".join(m.group(1) for line in str(state.get("output") or "").splitlines() for m in [NUMBERED_LINE_RX.match(line)] if m)
    elif p.get("tool") == "edit" and path in known and inp.get("oldString"):
        known[path] = known[path].replace(str(inp["oldString"]), str(inp.get("newString") or ""), -1 if inp.get("replaceAll") else 1)


def _tool_event(p: dict, t: float | None, cwd: str, known: dict[str, str]) -> dict:
    name, state = str(p.get("tool") or ""), _dict(p, "state")
    if "_" in name and name not in OWN_TOOLS_WITH_UNDERSCORE:
        name = f"mcp__{name}"  # it names an MCP tool server_tool
    inp, meta, status = _dict(state, "input"), _dict(state, "metadata"), state.get("status")
    error = str(state.get("error") or "")
    when = _dict(state, "time")
    ev = {"k": "tool", "t": parse_ts(when.get("start")) or t, "name": name, "raw_name": name, "add": 0, "rem": 0,
          "err": status != "completed", "by": None, "rejected": error.startswith(REJECTED)}
    if when.get("end"):
        ev["t_end"] = parse_ts(when["end"])
    if ev["rejected"]:
        ev.update(by="person", err=False)
    if name in ("bash", "shell"):
        cmd, folder = str(inp.get("command") or ""), str(inp.get("workdir") or cwd)
        ev.update({"name": "Bash", "cmd": clip(cmd, 300), "cls": classify_command(cmd, folder)})
        ev["err"] = ev["err"] or meta.get("exit") not in (0, None)
        if weakens_command(cmd, ev["cls"]):
            ev["weaken"] = True
        note_shell_writes(ev, cmd, folder)
    elif name in ("edit", "multiedit", "write"):
        path = str(inp.get("filePath") or "")
        diff = _dict(meta, "filediff")
        if name == "write":
            add, rem, added, removed = line_change(known.get(path, ""), str(inp.get("content") or ""))
        elif diff:
            _, _, added, removed = patch_counts(str(diff.get("patch") or meta.get("diff") or "").splitlines())
            add, rem = int(diff.get("additions") or 0), int(diff.get("deletions") or 0)
        else:
            pairs = inp.get("edits") if isinstance(inp.get("edits"), list) else [inp]
            old, new = ("\n".join(str(x.get(k) or "") for x in pairs if isinstance(x, dict)) for k in ("oldString", "newString"))
            add, rem, added, removed = line_change(old, new)
        ev.update({"name": "Write" if name == "write" else "Edit", "file": path, "add": add, "rem": rem,
                   "scratch": is_internal(path) or is_scratch(path), "sensitive": is_sensitive(path),
                   "instr": bool(INSTRUCTION_FILE_RX.search(path)), "weaken": bool(removed and weakens(added, removed))})
    elif name == "apply_patch":
        changed = [f for f in meta.get("files") or [] if isinstance(f, dict)]
        files = [str(f.get("movePath") or f.get("filePath") or "") for f in changed]
        ev.update({"add": sum(int(f.get("additions") or 0) for f in changed), "rem": sum(int(f.get("deletions") or 0) for f in changed),
                   "files": files, "file": files[0] if files else "",
                   "scratch": bool(files) and all(is_internal(f) or is_scratch(f) for f in files),
                   "sensitive": any(is_sensitive(f) for f in files), "instr": any(INSTRUCTION_FILE_RX.search(f) for f in files)})
    elif name == "task":
        ev.update({"name": "Agent", "parallel": True})
    elif name == "skill":
        ev.update({"name": "Skill", "skill": str(inp.get("name") or ""), "skill_custom": bool(meta.get("dir"))})
    elif name == "plan_exit":
        ev.update({"name": "ExitPlanMode", "plan": True, "plan_ok": status == "completed"})
    elif UI_CHECK_TOOL_RX.search(name):
        ev.update({"cls": "build", "cmd": name})
    return ev


def _answers(p: dict) -> tuple[str, str]:
    """The person's replies to the agent's questions, and the questions, one per line."""
    state = _dict(p, "state")
    asked, given = _dict(state, "input").get("questions"), _dict(state, "metadata").get("answers")
    if not isinstance(asked, list) or not isinstance(given, list):
        return "", ""
    pairs = [(str(q.get("question") or "").strip(), ", ".join(map(str, a))) for q, a in zip(asked, given)
             if isinstance(q, dict) and isinstance(a, list) and a]
    return "\n".join(a for _, a in pairs), "\n".join(q for q, _ in pairs)


def _session(row: dict, messages: list[dict], parts: dict[str, list[dict]], db_path: str, cutoff: float | None) -> dict:
    sid, cwd = str(row["id"]), str(row.get("directory") or "")
    instr, standing = instruction_file(cwd)
    s = {"id": sid, "tool": "opencode", "file": db_path, "cwd": cwd, "entrypoint": "opencode", "branch": None, "script": False,
         "events": [], "bad_lines": 0, "integrity": {"out_of_order": 0, "no_request_id": 0, "missing_parent": 0},
         "duplicate": False, "instruction_file": instr, "standing_checks": standing, "absolutely_right": 0,
         "decisions_logged": False}
    tag = f"{sid[-8:]}{zlib.crc32((db_path + sid).encode()) & 0xffff:04x}"
    models, tok, known = {}, dict.fromkeys(TOKEN_KEYS, 0), {}
    last_agent, last_agent_t, own_commands = "", None, set()

    def human(t, text, via, i, **extra):
        s["events"].append({"k": "human", "t": t, "id": f"{tag}-{i:05d}-{len(s['events'])}", "via": via, "text": text, "sel": False,
                            "open_file": False, "img": 0, "att_file": False, "cmd": None, "mode": None,
                            "prev_agent": clip(last_agent[-600:], 600),
                            "since_agent": (t - last_agent_t) if (t and last_agent_t) else None, **extra})

    for i, m in enumerate(messages):
        d, mine = m["data"], parts.get(m["id"], [])
        t = _created(d)
        if cutoff and t is not None and t < cutoff:
            for p in mine:
                _follow(p, known)
            continue
        if d.get("role") == "user":
            if any(p.get("type") == "compaction" for p in mine):
                s["events"].append({"k": "compact", "t": t})
                continue
            files = [p for p in mine if p.get("type") == "file"]
            images = sum(1 for p in files if str(p.get("mime") or "").startswith("image/"))
            command = next((p for p in mine if p.get("type") == "subtask" and p.get("command")), None)
            text = _typed(mine)
            if any(str(p.get("text") or "").startswith(OWN_COMMAND) for p in mine if p.get("synthetic")):
                own_commands.add(m["id"])
            if text or images or command:
                planning = d.get("agent") == "plan"
                human(t, text, "command" if command else "prompt", i, img=images, att_file=len(files) > images,
                      cmd=f"/{command['command']}" if command else None, mode="plan" if planning else None, plan_mode=planning)
            continue
        if d.get("role") != "assistant":
            continue
        if d.get("parentID") in own_commands:
            for p in mine:
                state = _dict(p, "state")
                if p.get("type") == "tool":
                    cmd = str(_dict(state, "input").get("command") or "")
                    s["events"].append({"k": "human_cmd", "t": parse_ts(_dict(state, "time").get("start")) or t, "cmd": clip(cmd, 300),
                                        "cls": classify_command(cmd, cwd), "err": _dict(state, "metadata").get("exit") not in (0, None)})
            continue
        model, used = str(d.get("modelID") or ""), _dict(d, "tokens")
        cache = _dict(used, "cache")
        if model and not d.get("summary"):
            models[model] = models.get(model, 0) + 1
        tok["input"] += int(used.get("input") or 0)
        tok["output"] += int(used.get("output") or 0) + int(used.get("reasoning") or 0)
        tok["cache_read"] += int(cache.get("read") or 0)
        tok["cache_write"] += int(cache.get("write") or 0)
        for p in mine:
            if p.get("type") == "text" and p.get("text"):
                last_agent = str(p["text"])
                s["absolutely_right"] += bool(ABSOLUTELY_RIGHT_RX.search(last_agent))
            elif p.get("type") == "tool":
                ev = _tool_event(p, t, cwd, known)
                _follow(p, known)
                s["events"].append(ev)
                error = str(_dict(p, "state").get("error") or "")
                if ev["rejected"] and FEEDBACK in error:
                    human(ev.get("t_end") or ev["t"], error.split(FEEDBACK, 1)[1].strip(), "reject_reason", i)
                elif p.get("tool") == "question" and _answers(p)[0]:
                    answer, question = _answers(p)
                    human(ev.get("t_end") or ev["t"], answer, "answer", i, prev_agent=clip(question[-600:], 600))
        last_agent_t = parse_ts(_dict(d, "time").get("completed")) or t
        if _dict(d, "error").get("name") == "MessageAbortedError":
            s["events"].append({"k": "interrupt", "t": last_agent_t})
    times = [ev["t"] for ev in s["events"] if ev.get("t")]
    s["start"], s["end"] = (min(times), max(times)) if times else (None, None)
    s["replies"] = {"models": models, "tokens": tok}
    s["subagent_starts"], s["subagent_replies"], s["subagent_spans"] = [], None, []
    return s


def _add_subagent(parent: dict, child: dict) -> None:
    """A subagent has a session of its own whose prompt the agent wrote, so its work goes to the session that started it."""
    times = [ev["t"] for ev in child["events"] if ev.get("t")]
    if not times:
        return
    parent["subagent_starts"].append(min(times))
    parent["subagent_spans"] += runs(times)
    have = parent["subagent_replies"] or {"models": {}, "tokens": dict.fromkeys(TOKEN_KEYS, 0)}
    for m, n in child["replies"]["models"].items():
        have["models"][m] = have["models"].get(m, 0) + n
    for k in TOKEN_KEYS:
        have["tokens"][k] += child["replies"]["tokens"][k]
    parent["subagent_replies"] = have
    edits = [{k: v for k, v in ev.items() if k != "cls"} for ev in child["events"]
             if ev.get("k") == "tool" and ev.get("t") and (ev["name"] in ("Edit", "Write", "apply_patch") or ev.get("wrote"))]
    add_subagent_edits(parent, [dict(ev, sub=True) for ev in edits])


def _read_db(con, db_path: str, cutoff: float | None, year_start: float | None, out: dict) -> None:
    earliest = min((x for x in (cutoff, year_start) if x), default=None)
    rows = {r["id"]: dict(r) for r in con.execute("SELECT * FROM session ORDER BY time_created")}

    def root_of(sid: str) -> str:
        for _ in range(20):
            parent = rows[sid].get("parent_id")
            if parent not in rows:
                break
            sid = parent
        return sid

    seen, built, children = set(), {}, []
    for sid, row in rows.items():
        child = root_of(sid) != sid
        updated = parse_ts(row.get("time_updated"))
        if (earliest and updated and updated < earliest) or _is_script(rows[root_of(sid)]):
            continue
        messages = []
        for m in con.execute("SELECT id, data FROM message WHERE session_id = ? ORDER BY time_created, id", (sid,)):
            d = _json(m["data"])
            # a forked session starts with copies of the messages it was forked from
            key = (_dict(d, "time").get("created"), d.get("role"), d.get("modelID"))
            if child or key not in seen:
                seen.add(key)
                messages.append({"id": m["id"], "data": d})
        recent = not (cutoff and updated and updated < cutoff)
        if child and not recent:
            continue
        parts: dict[str, list[dict]] = {}
        wanted = [m["id"] for m in messages if recent or m["data"].get("role") == "user"]
        for mid in wanted:
            parts[mid] = [_json(p["data"]) for p in con.execute("SELECT data FROM part WHERE message_id = ? ORDER BY id", (mid,))]
        if not child:
            times = [t for m in messages if m["data"].get("role") == "user" and _typed(parts.get(m["id"], []))
                     for t in [_created(m["data"])] if t and (not year_start or t >= year_start)]
            out["year_times"] += times
            out["year_sessions"] += bool(times)
        if recent:
            s = _session(row, messages, parts, db_path, cutoff)
            if child:
                children.append((root_of(sid), s))
            else:
                built[sid] = s
    for root, child in children:
        if root in built:
            _add_subagent(built[root], child)
    out["sessions"] += [s for s in built.values() if any(ev.get("k") == "human" for ev in s["events"])]


def read_all(cutoff: float | None, year_start: float | None = None, db_paths: list[str] | None = None) -> dict:
    """{found, sessions (from cutoff), year_times (prompt times from year_start), year_sessions, skipped (a reason or None)}."""
    db_paths = find_dbs() if db_paths is None else db_paths
    out = {"found": bool(db_paths), "sessions": [], "year_times": [], "year_sessions": 0, "skipped": None}
    for db_path in db_paths:
        try:
            with _open_copy(db_path) as con:
                _read_db(con, db_path, cutoff, year_start, out)
        except (OSError, sqlite3.Error):
            out["skipped"] = "Some of OpenCode's history could not be read, so it may be incomplete."
    out["year_times"].sort()
    return out
