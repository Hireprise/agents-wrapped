"""Readers for the agents Pairprint doesn't cover: Gemini CLI, Antigravity CLI, Cursor and Grok Build.

Each returns Pairprint-shaped sessions (the person's side) and aw_usage records (the agent's side).
Formats come from each tool's source (Gemini CLI) or from parsers that read the real files (the rest); see
references/sources.md. A field a tool doesn't log is left out, never guessed: Antigravity names no model,
Cursor keeps no token counts, Grok Build keeps no prompt text.
"""
from __future__ import annotations

import difflib
import glob
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from urllib.parse import unquote, urlparse

from aw_usage import blank, edit, lines, reply, seen, shell_word
from pp_common import INSTRUCTION_FILE_RX, classify_command, clip, is_internal, is_sensitive, parse_ts

SHELL_NAMES = {"run_shell_command", "run_command", "run_terminal_cmd", "run_terminal_command_v2", "shell"}
WRITE_NAMES = {"write_file", "write_to_file", "write", "create_file"}
EDIT_RX = re.compile(r"replace|edit|patch|write", re.I)
PATH_KEYS = ("file_path", "TargetFile", "target_file", "AbsolutePath", "path", "Path", "relativeWorkspacePath", "filePath")
REQUEST_RX = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)
QUERY_RX = re.compile(r"<user_query>\s*(.*?)\s*</user_query>", re.S)


def ts(v) -> float | None:
    """ISO strings, or epoch numbers in seconds or milliseconds."""
    if isinstance(v, (int, float)) and v > 0:
        return v / 1000 if v > 1e11 else float(v)
    if isinstance(v, str) and v.isdigit():
        return ts(int(v))
    return parse_ts(v)


def session(agent: str, sid: str, path: str, cwd: str, entry: str) -> dict:
    return {"id": sid, "tool": agent, "file": path, "cwd": cwd, "entrypoint": entry, "branch": None, "script": False,
            "events": [], "bad_lines": 0, "integrity": {"out_of_order": 0, "no_request_id": 0, "missing_parent": 0},
            "instruction_file": False, "standing_checks": False, "subagent_starts": [], "duplicate": False}


def finish(s: dict) -> dict:
    times = [ev["t"] for ev in s["events"] if ev.get("t")]
    s["start"], s["end"] = (min(times), max(times)) if times else (None, None)
    return s


def human(s: dict, t: float | None, text: str, last_agent: str = "", last_t: float | None = None) -> None:
    text = (text or "").strip()
    via = "command" if text.startswith("/") else "prompt"
    s["events"].append({"k": "human", "t": t, "id": f"{s['id'][:8]}-{len(s['events']):05d}", "via": via, "text": text,
                        "sel": False, "open_file": False, "img": 0, "att_file": False, "cmd": text.split()[0] if via == "command" else None,
                        "mode": None, "prev_agent": clip(last_agent[-600:], 600),
                        "since_agent": (t - last_t) if (t and last_t) else None})


def arg_path(args: dict) -> str:
    return next((str(args[k]) for k in PATH_KEYS if isinstance(args.get(k), str) and args.get(k)), "")


def diff_counts(old: str, new: str) -> tuple[int, int]:
    a, r = 0, 0
    for op in difflib.ndiff((old or "").splitlines(), (new or "").splitlines()):
        a += op.startswith("+ ")
        r += op.startswith("- ")
    return a, r


def tool(s: dict, rec: dict, t: float | None, name: str, args: dict, cwd: str, status: str = "") -> None:
    """One tool call into both views. Shell and file-edit tools get Pairprint's Bash/Edit/Write names so its patterns apply."""
    rec["tools"][name] += 1
    ev = {"k": "tool", "t": t, "name": name, "add": 0, "rem": 0, "err": status == "error", "by": None,
          "rejected": status in ("cancelled", "rejected", "denied")}
    if name in SHELL_NAMES:
        cmd = str(args.get("command") or args.get("CommandLine") or args.get("cmd") or "")
        ev.update({"name": "Bash", "cmd": clip(cmd, 300), "cls": classify_command(cmd, args.get("Cwd") or args.get("dir_path") or cwd)})
        w = shell_word(cmd)
        if w:
            rec["shell"][w] += 1
    elif EDIT_RX.search(name):
        path = arg_path(args)
        if path:
            if name in WRITE_NAMES:
                a, r = len(str(args.get("content") or args.get("CodeContent") or args.get("contents") or "").splitlines()), 0
                ev["name"] = "Write"
            else:
                a, r = diff_counts(str(args.get("old_string") or args.get("TargetContent") or ""),
                                   str(args.get("new_string") or args.get("ReplacementContent") or ""))
                for ch in args.get("ReplacementChunks") or []:
                    if isinstance(ch, dict):
                        ca, cr = diff_counts(str(ch.get("TargetContent") or ""), str(ch.get("ReplacementContent") or ""))
                        a, r = a + ca, r + cr
                ev["name"] = "Edit"
            ev.update({"file": path, "add": a, "rem": r, "scratch": is_internal(path), "sensitive": is_sensitive(path),
                       "instr": bool(INSTRUCTION_FILE_RX.search(path))})
            if not ev["rejected"] and not ev["err"]:
                edit(rec, path)
                lines(rec, path, a, r)
    elif name in ("spawn_agent", "delegate", "subagent", "task"):
        ev["parallel"] = True
    s["events"].append(ev)


def decode_args(args) -> dict:
    """Antigravity stores each argument as a JSON-encoded string."""
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return {}
    if not isinstance(args, dict):
        return {}
    out = {}
    for k, v in args.items():
        if isinstance(v, str) and v[:1] in "\"[{":
            try:
                v = json.loads(v)
            except ValueError:
                pass
        out[k] = v
    return out


# ---------- Gemini CLI ----------

def gemini_home() -> str:
    env = os.environ.get("GEMINI_CLI_HOME")
    return os.path.join(env, ".gemini") if env else os.path.expanduser("~/.gemini")


def gemini_root(arg: str | None = None) -> str | None:
    cands = [arg] if arg else [os.path.join(gemini_home(), "tmp"), os.path.expanduser("~/.cache/.gemini/tmp")]
    return next((c for c in cands if c and os.path.isdir(c)), None)


def gemini_projects(root: str) -> dict[str, str]:
    """Project slug -> folder, from projects.json and each slug's .project_root."""
    out = {}
    try:
        with open(os.path.join(os.path.dirname(root), "projects.json"), encoding="utf-8") as fh:
            for path, slug in (json.load(fh).get("projects") or {}).items():
                out[str(slug)] = path
    except (OSError, ValueError, AttributeError):
        pass
    for marker in glob.glob(os.path.join(root, "*", ".project_root")):
        try:
            with open(marker, encoding="utf-8") as fh:
                out.setdefault(os.path.basename(os.path.dirname(marker)), fh.read().strip())
        except OSError:
            pass
    return out


def gemini_files(root: str, cutoff: float | None) -> list[tuple[str, str, str | None]]:
    """(path, project slug, parent session id) per chat file; subagent chats sit in chats/<parentSessionId>/."""
    out = []
    for slug_dir in glob.glob(os.path.join(root, "*")):
        chats = os.path.join(slug_dir, "chats")
        if not os.path.isdir(chats):
            continue
        slug = os.path.basename(slug_dir)
        for d, _, fs in os.walk(chats):
            parent = None if os.path.normpath(d) == os.path.normpath(chats) else os.path.basename(d)
            for f in fs:
                if not f.endswith((".jsonl", ".json")):
                    continue
                p = os.path.join(d, f)
                try:
                    if cutoff and os.path.getmtime(p) < cutoff:
                        continue
                except OSError:
                    continue
                out.append((p, slug, parent))
    return out


def gemini_replay(path: str) -> tuple[dict, list[dict]]:
    """Replays a chat file: the last line per message id wins, $rewindTo drops a message and all after it."""
    if path.endswith(".json"):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return {}, []
        return (d, [m for m in d.get("messages") or [] if isinstance(m, dict)]) if isinstance(d, dict) else ({}, [])
    meta, order, by_id = {}, [], {}
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return {}, []
    with fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            if "$set" in o:
                meta.update(o["$set"] if isinstance(o["$set"], dict) else {})
            elif "$rewindTo" in o:
                rid = o["$rewindTo"]
                if rid in by_id:
                    cut = order.index(rid)
                    for gone in order[cut:]:
                        by_id.pop(gone, None)
                    order = order[:cut]
            elif "$patch" in o:
                continue
            elif o.get("id") and o.get("type"):
                if o["id"] not in by_id:
                    order.append(o["id"])
                by_id[o["id"]] = o
            elif "sessionId" in o:
                meta.update(o)
    return meta, [by_id[i] for i in order]


def parts_text(content) -> tuple[str, bool]:
    """Text of a message's parts, and whether it carries a tool result (Gemini records those as user messages)."""
    if isinstance(content, str):
        return content, False
    text, tool_result = [], False
    for p in content or []:
        if isinstance(p, dict):
            if "functionResponse" in p:
                tool_result = True
            if isinstance(p.get("text"), str):
                text.append(p["text"])
        elif isinstance(p, str):
            text.append(p)
    return "\n".join(text), tool_result


def gemini_file(path: str, slug: str, parent: str | None, projects: dict, cutoff: float | None) -> tuple[dict | None, dict | None]:
    meta, msgs = gemini_replay(path)
    sid = str(meta.get("sessionId") or os.path.splitext(os.path.basename(path))[0])
    cwd = projects.get(slug, "")
    s = session("gemini-cli", sid, path, cwd, "gemini")
    s["script"] = parent is not None or meta.get("kind") not in (None, "main")
    rec = blank("gemini-cli", parent or sid, cwd, "Terminal")
    last_agent, last_t = "", None
    for m in msgs:
        t = ts(m.get("timestamp"))
        if cutoff and t is not None and t < cutoff:
            continue
        if m.get("type") == "user":
            text, is_result = parts_text(m.get("displayContent") or m.get("content"))
            text = text.strip()
            if is_result or not text or text.startswith(("?", "<session_context>", "<hook_context>")):
                continue
            human(s, t, text, last_agent, last_t)
        elif m.get("type") == "gemini":
            tok = m.get("tokens") if isinstance(m.get("tokens"), dict) else {}
            cached = int(tok.get("cached") or 0)
            reply(rec, str(m.get("model") or ""), int(tok.get("output") or 0) + int(tok.get("thoughts") or 0),
                  max(0, int(tok.get("input") or 0) - cached), cached)
            seen(rec, t)
            text, _ = parts_text(m.get("content"))
            if text:
                last_agent, last_t = text, t
            for c in m.get("toolCalls") or []:
                if isinstance(c, dict):
                    tool(s, rec, ts(c.get("timestamp")) or t, str(c.get("name") or ""), decode_args(c.get("args")), cwd,
                         str(c.get("status") or ""))
    return finish(s), (rec if rec["first"] is not None else None)


# ---------- Antigravity CLI ----------

def antigravity_root(arg: str | None = None) -> str | None:
    cands = [arg] if arg else [os.path.join(gemini_home(), "antigravity-cli")]
    return next((c for c in cands if c and os.path.isdir(os.path.join(c, "brain"))), None)


def antigravity_workspaces(root: str) -> dict[str, str]:
    out = {}
    try:
        with open(os.path.join(root, "history.jsonl"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if isinstance(o, dict) and o.get("conversationId") and o.get("workspace"):
                    out[str(o["conversationId"])] = str(o["workspace"])
    except OSError:
        pass
    return out


def antigravity_files(root: str, cutoff: float | None) -> list[tuple[str, str]]:
    """(transcript, conversation id); transcript_full.jsonl survives compaction, transcript.jsonl doesn't."""
    out = []
    for conv in glob.glob(os.path.join(root, "brain", "*")):
        logs = os.path.join(conv, ".system_generated", "logs")
        p = next((os.path.join(logs, f) for f in ("transcript_full.jsonl", "transcript.jsonl") if os.path.isfile(os.path.join(logs, f))), None)
        if not p:
            continue
        try:
            if cutoff and os.path.getmtime(p) < cutoff:
                continue
        except OSError:
            continue
        out.append((p, os.path.basename(conv)))
    return out


def antigravity_file(path: str, cid: str, workspaces: dict, cutoff: float | None) -> tuple[dict | None, dict | None]:
    cwd = workspaces.get(cid, "")
    if cwd.startswith("file://"):
        cwd = unquote(urlparse(cwd).path)
    s = session("antigravity", cid, path, cwd, "agy")
    rec = blank("antigravity", cid, cwd, "Terminal")
    last_agent, last_t = "", None
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return None, None
    with fh:
        for line in fh:
            try:
                st = json.loads(line)
            except ValueError:
                continue
            if not isinstance(st, dict):
                continue
            t = ts(st.get("created_at"))
            if cutoff and t is not None and t < cutoff:
                continue
            kind, src = st.get("type"), st.get("source")
            if kind == "USER_INPUT" and src in ("USER_EXPLICIT", None):
                content = str(st.get("content") or "")
                m = REQUEST_RX.search(content)
                human(s, t, m.group(1) if m else content, last_agent, last_t)
            elif kind == "PLANNER_RESPONSE":
                cached = int(st.get("cache_read_tokens") or 0)
                reply(rec, "", int(st.get("output_tokens") or 0), max(0, int(st.get("input_tokens") or 0) - cached), cached)
                seen(rec, t)
                if st.get("content"):
                    last_agent, last_t = str(st["content"]), t
                for c in st.get("tool_calls") or []:
                    if isinstance(c, dict):
                        tool(s, rec, t, str(c.get("name") or ""), decode_args(c.get("args")), cwd)
    return finish(s), (rec if rec["first"] is not None else None)


# ---------- Cursor (state.vscdb) ----------

def cursor_user_dir() -> str | None:
    if sys.platform == "win32":
        base = os.path.join(os.environ.get("APPDATA", ""), "Cursor", "User")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support/Cursor/User")
    else:
        base = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "Cursor", "User")
    return base if os.path.isfile(os.path.join(base, "globalStorage", "state.vscdb")) else None


def open_copy(db: str, tmp: str) -> sqlite3.Connection:
    """A read-only copy with its write-ahead log, so a running Cursor is never locked or changed."""
    dst = os.path.join(tmp, os.path.basename(db))
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(db + suffix):
            shutil.copy2(db + suffix, dst + suffix)
    return sqlite3.connect(f"file:{dst}?mode=ro", uri=True)


def kv_json(v):
    if isinstance(v, bytes):
        v = v.decode("utf-8", errors="replace")
    try:
        return json.loads(v) if isinstance(v, str) else None
    except ValueError:
        return None


def cursor_composer_folders(user_dir: str) -> dict[str, str]:
    """composerId -> project folder, from each workspace's own state.vscdb."""
    out = {}
    for wj in glob.glob(os.path.join(user_dir, "workspaceStorage", "*", "workspace.json")):
        try:
            with open(wj, encoding="utf-8") as fh:
                folder = json.load(fh).get("folder") or ""
            con = sqlite3.connect(f"file:{os.path.join(os.path.dirname(wj), 'state.vscdb')}?mode=ro&immutable=1", uri=True)
            try:
                rows = con.execute("SELECT key, value FROM ItemTable WHERE key IN ('composer.composerData', 'composer.composerHeaders')").fetchall()
            finally:
                con.close()
        except (OSError, ValueError, sqlite3.Error, AttributeError):
            continue
        path = unquote(urlparse(folder).path) if folder.startswith("file:") else folder
        if re.match(r"^/[A-Za-z]:", path):
            path = path[1:]
        for _, v in rows:
            d = kv_json(v) or {}
            for c in d.get("allComposers") or d.get("composers") or []:
                if isinstance(c, dict) and c.get("composerId"):
                    out[c["composerId"]] = path
    return out


def cursor_read(user_dir: str, cutoff: float | None) -> tuple[list[dict], list[dict]]:
    sessions, usage = [], []
    folders = cursor_composer_folders(user_dir)
    tmp = tempfile.mkdtemp(prefix="agent-wrapped-")
    try:
        con = open_copy(os.path.join(user_dir, "globalStorage", "state.vscdb"), tmp)
        try:
            composers = {k.split(":", 1)[1]: kv_json(v) or {} for k, v in
                         con.execute("SELECT key, value FROM cursorDiskKV WHERE key LIKE 'composerData:%'")}
            bubbles: dict[str, list[dict]] = {}
            for k, v in con.execute("SELECT key, value FROM cursorDiskKV WHERE key LIKE 'bubbleId:%'"):
                parts = k.split(":")
                b = kv_json(v)
                if len(parts) >= 3 and isinstance(b, dict):
                    b.setdefault("bubbleId", parts[2])
                    bubbles.setdefault(parts[1], []).append(b)
        finally:
            con.close()
    except (OSError, sqlite3.Error):
        return [], []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for cid, comp in composers.items():
        order = [h.get("bubbleId") for h in comp.get("fullConversationHeadersOnly") or [] if isinstance(h, dict)]
        bs = {b.get("bubbleId"): b for b in bubbles.get(cid, [])}
        seq = [bs[i] for i in order if i in bs] or [b for b in comp.get("conversation") or [] if isinstance(b, dict)] \
            or sorted(bs.values(), key=lambda b: ts(b.get("createdAt")) or 0)
        if not seq:
            continue
        cwd = folders.get(cid, "")
        s = session("cursor", cid, "state.vscdb", cwd, "cursor")
        rec = blank("cursor", cid, cwd, "Cursor app")
        t_prev = ts(comp.get("createdAt"))
        last_agent, last_t = "", None
        for b in seq:
            timing = b.get("timingInfo") if isinstance(b.get("timingInfo"), dict) else {}
            t = ts(b.get("createdAt") or timing.get("clientStartTime")) or t_prev
            t_prev = t or t_prev
            if cutoff and t is not None and t < cutoff:
                continue
            if b.get("type") == 1:
                text = str(b.get("text") or "")
                m = QUERY_RX.search(text)
                human(s, t, m.group(1) if m else text, last_agent, last_t)
            elif b.get("type") == 2:
                tf = b.get("toolFormerData") if isinstance(b.get("toolFormerData"), dict) else None
                if tf:
                    tool(s, rec, t, str(tf.get("name") or ""), decode_args(tf.get("params") or tf.get("rawArgs")), cwd,
                         str(tf.get("status") or ""))
                    continue
                tc = b.get("tokenCount") if isinstance(b.get("tokenCount"), dict) else {}
                model = str((b.get("modelInfo") or {}).get("modelName") or "") if isinstance(b.get("modelInfo"), dict) else ""
                reply(rec, model, int(tc.get("outputTokens") or 0), int(tc.get("inputTokens") or 0))
                seen(rec, t)
                if b.get("text"):
                    last_agent, last_t = str(b["text"]), t
        if any(ev.get("k") == "human" for ev in s["events"]):
            sessions.append(finish(s))
        if rec["first"] is not None:
            usage.append(rec)
    return sessions, usage


# ---------- Grok Build (the renamed Cursor CLI and app, ~/.grok) ----------

def grok_root(arg: str | None = None) -> str | None:
    base = arg or os.environ.get("GROK_HOME") or os.path.expanduser("~/.grok")
    p = os.path.join(base, "agent-host", "sessions")
    return p if os.path.isdir(p) else None


def grok_read(root: str, cutoff: float | None) -> tuple[list[dict], list[dict]]:
    """Grok Build keeps per-turn usage in JSON but the prompts only in an undocumented SQLite file: each turn counts
    as a prompt with no words, so the clock and streak cards work and the word facts skip it."""
    sessions, usage = [], []
    for d in glob.glob(os.path.join(root, "*")):
        try:
            with open(os.path.join(d, "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            with open(os.path.join(d, "usage.json"), encoding="utf-8") as fh:
                use = json.load(fh)
        except (OSError, ValueError):
            continue
        sid = str(meta.get("sessionId") or os.path.basename(d))
        cwd = next(iter(meta.get("workspacePaths") or []), "")
        origin = str(meta.get("origin") or "")
        s = session("grok-build", sid, d, cwd, origin)
        rec = blank("grok-build", sid, cwd, "Terminal" if origin == "cli" else "Grok Build app")
        for turn in use.get("turns") or []:
            if not isinstance(turn, dict):
                continue
            t = ts(turn.get("endedAt"))
            if cutoff and t is not None and t < cutoff:
                continue
            s["events"].append({"k": "human", "t": t, "id": f"{sid[:8]}-{len(s['events']):05d}", "via": "prompt", "text": "",
                                "sel": False, "open_file": False, "img": 0, "att_file": False, "cmd": None, "mode": None,
                                "prev_agent": "", "since_agent": None})
            mu = turn.get("modelUsage") if isinstance(turn.get("modelUsage"), dict) else {}
            model = next(iter(mu), "")
            cached = int(turn.get("cachedReadTokens") or 0)
            reply(rec, model, int(turn.get("outputTokens") or 0), max(0, int(turn.get("inputTokens") or 0) - cached), cached,
                  int(turn.get("cacheCreationTokens") or 0))
            seen(rec, t)
        if s["events"]:
            sessions.append(finish(s))
        if rec["first"] is not None:
            usage.append(rec)
    return sessions, usage
