"""Read Codex CLI rollouts (~/.codex/sessions/**/rollout-*.jsonl) into Pairprint sessions.

Experimental: written from the published rollout format, not checked against a large set of real files.
"""
from __future__ import annotations

import json
import os
import re
import zlib
from collections import Counter

from .pp_claude import ABSOLUTELY_RIGHT_RX, instruction_file, standing_check_files
from .pp_common import (INSTRUCTION_FILE_RX, classify_command, clip, is_internal, is_sensitive, parse_ts, shell_writes, weakens,
                       weakens_command)

INJECTED = ("<user_instructions>", "<environment_context>", "# AGENTS.md instructions", "<turn_aborted>")
REJECT_RX = re.compile(r"rejected by user|denied by user|user denied|aborted by user", re.I)
PATCH_FILE_RX = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+)$", re.M)


def _zstd_open(path: str):
    """Cold rollouts are zstd-compressed since mid 2026; Python 3.14 reads them, older Pythons need the zstandard package."""
    try:
        from compression import zstd  # type: ignore[import-not-found]
        return zstd.open(path, "rt", encoding="utf-8", errors="replace")
    except ImportError:
        pass
    try:
        import io
        import zstandard  # type: ignore[import-not-found]
        return io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(open(path, "rb")), encoding="utf-8", errors="replace")
    except ImportError:
        return None


def open_rollout(path: str):
    """A text handle on a rollout, or None for a compressed one this Python can't read."""
    if path.endswith(".zst"):
        return _zstd_open(path)
    return open(path, encoding="utf-8", errors="replace")


def rollout_files(roots: list[str], cutoff: float | None) -> tuple[list[str], int]:
    """Rollout files changed since cutoff, skipping a .zst whose plain .jsonl sibling exists; also how many .zst can't be read."""
    files, unreadable = [], 0
    for root in roots:
        for d, _, fs in os.walk(root):
            names = set(fs)
            for f in fs:
                if not (f.endswith(".jsonl") or f.endswith(".jsonl.zst")):
                    continue
                if f.endswith(".zst") and f[:-4] in names:
                    continue
                p = os.path.join(d, f)
                try:
                    if cutoff and os.path.getmtime(p) < cutoff:
                        continue
                except OSError:
                    continue
                if f.endswith(".zst") and not _can_zstd():
                    unreadable += 1
                    continue
                files.append(p)
    return files, unreadable


def _can_zstd() -> bool:
    try:
        from compression import zstd  # type: ignore[import-not-found]  # noqa: F401
        return True
    except ImportError:
        pass
    try:
        import zstandard  # type: ignore[import-not-found]  # noqa: F401
        return True
    except ImportError:
        return False


def user_text(r: dict) -> str | None:
    """The typed text of a user turn: event_msg user_message (legacy rollouts) or a completed UserMessage item (paginated)."""
    p = r.get("payload") or {}
    if r.get("type") != "event_msg":
        return None
    if p.get("type") == "user_message":
        return str(p.get("message") or "")
    item = p.get("item") if p.get("type") == "item_completed" and isinstance(p.get("item"), dict) else None
    if item and item.get("type") == "UserMessage":
        return "\n".join(str(c.get("text") or "") for c in item.get("content") or [] if isinstance(c, dict))
    return None


def find_root(arg: str | None = None) -> list[str]:
    home = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
    cands = [arg] if arg else [os.path.join(home, "sessions"), os.path.join(home, "archived_sessions")]
    return [c for c in cands if c and os.path.isdir(c)]


def _cmd_from_args(args) -> str:
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return args
    if not isinstance(args, dict):
        return ""
    c = args.get("command", args.get("cmd", ""))
    if isinstance(c, list):
        if len(c) >= 3 and c[0] in ("bash", "sh", "zsh", "pwsh", "powershell") and c[1] in ("-lc", "-c", "-Command"):
            return str(c[2])
        return " ".join(str(x) for x in c)
    return str(c or "")


def _output(raw):
    text, code = "", None
    if isinstance(raw, str):
        try:
            obj = json.loads(raw)
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            text = str(obj.get("output") or "")
            md = obj.get("metadata") or {}
            code = md.get("exit_code") if isinstance(md, dict) else None
        else:
            text = raw
    elif isinstance(raw, dict):
        text = str(raw.get("output") or raw.get("content") or "")
        code = (raw.get("metadata") or {}).get("exit_code") if isinstance(raw.get("metadata"), dict) else None
    if code is None:
        m = re.search(r"(?:Exit code|exit code|Process exited with code):?\s*(-?\d+)", text)
        if m:
            code = int(m.group(1))
    return text, code


def _patch_stats(patch: str):
    """Added and removed lines, the lines added to files that already existed, and the files touched."""
    added, removed, added_to_existing = [], [], []
    new_file = False
    for ln in (patch or "").splitlines():
        if ln.startswith("***"):
            new_file = ln.startswith("*** Add File")
            continue
        if ln.startswith("@@"):
            continue
        if ln.startswith("+"):
            added.append(ln[1:])
            if not new_file:
                added_to_existing.append(ln[1:])
        elif ln.startswith("-"):
            removed.append(ln[1:])
    files = [m.group(2).strip() for m in PATCH_FILE_RX.finditer(patch or "")]
    return added, removed, added_to_existing, files


def read_session(path: str, cutoff: float | None = None) -> dict | None:
    rows = []
    try:
        fh = open_rollout(path)
        if fh is None:
            return None
        with fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict):
                    rows.append(e)
    except OSError:
        return None
    meta = next((r.get("payload") or {} for r in rows if r.get("type") == "session_meta"), {})
    cwd = meta.get("cwd") or ""
    originator = str(meta.get("originator") or "")
    sid = str(meta.get("id") or os.path.splitext(os.path.basename(path))[0])
    git = meta.get("git") if isinstance(meta.get("git"), dict) else {}
    session = {"id": sid, "tool": "codex", "file": path, "cwd": cwd, "entrypoint": originator, "branch": git.get("branch"),
               "script": "exec" in originator.lower() or "sdk" in originator.lower(), "events": [], "bad_lines": 0,
               "integrity": {"out_of_order": 0, "no_request_id": 0, "missing_parent": 0}}
    if session["script"]:
        return session
    instr, standing = instruction_file(cwd)
    session["instruction_file"] = instr
    session["standing_checks"] = standing or standing_check_files(None, "codex")
    has_event_user = any(user_text(r) is not None for r in rows)
    has_usage_records = any(r.get("type") == "token_usage_record" for r in rows)
    seen_responses: set = set()
    events, calls = session["events"], {}
    last_agent, last_agent_t, policy, sandboxed, prev_t = "", None, None, False, None
    model, models, tok = str(meta.get("model") or ""), Counter(), {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for row_no, r in enumerate(rows):
        t = parse_ts(r.get("timestamp"))
        if t is not None:
            if prev_t is not None and t < prev_t - 5:
                session["integrity"]["out_of_order"] += 1
            prev_t = t if prev_t is None else max(prev_t, t)
        if cutoff and t is not None and t < cutoff:
            continue
        p = r.get("payload") or {}
        typ, pt = r.get("type"), p.get("type")
        text = None
        if typ == "turn_context":
            model = str(p.get("model") or model)
            policy = p.get("approval_policy")
            sp = p.get("sandbox_policy")
            mode = sp.get("mode") if isinstance(sp, dict) else sp
            sandboxed = mode in ("workspace-write", "read-only")
            continue
        if user_text(r) is not None:
            text = user_text(r)
        elif typ == "response_item" and pt == "message" and p.get("role") == "user" and not has_event_user:
            text = "\n".join(c.get("text", "") for c in p.get("content") or [] if isinstance(c, dict))
        if text is not None:
            if text.lstrip().startswith(INJECTED) or not text.strip():
                continue
            events.append({"k": "human", "t": t, "id": f"{sid[:8]}{zlib.crc32(path.encode()) & 0xffff:04x}-{row_no:05d}", "via": "prompt", "text": text.strip(),
                           "sel": False, "open_file": False, "img": len(p.get("images") or []), "att_file": False,
                           "cmd": None, "mode": policy, "prev_agent": clip(last_agent[-600:], 600),
                           "since_agent": (t - last_agent_t) if (t and last_agent_t) else None})
            continue
        if typ == "token_usage_record":
            # one record per model response; the newest rollouts write these, so they win over token_count
            rid = p.get("response_id")
            u = p.get("usage") if isinstance(p.get("usage"), dict) else None
            if u and rid not in seen_responses:
                seen_responses.add(rid)
                cached = int(u.get("cached_input_tokens") or 0)
                tok["input"] += max(0, int(u.get("input_tokens") or 0) - cached)
                tok["cache_read"] += cached
                tok["cache_write"] += int(u.get("cache_write_input_tokens") or 0)
                tok["output"] += int(u.get("output_tokens") or 0)
                if p.get("model") or model:
                    models[str(p.get("model") or model)] += 1
            continue
        if typ == "event_msg" and pt == "token_count" and not has_usage_records:
            # last_token_usage is per request, so summing it respects the cutoff; cached input is part of input_tokens
            u = (p.get("info") or {}).get("last_token_usage") if isinstance(p.get("info"), dict) else None
            if isinstance(u, dict):
                cached = int(u.get("cached_input_tokens") or 0)
                tok["input"] += max(0, int(u.get("input_tokens") or 0) - cached)
                tok["cache_read"] += cached
                tok["output"] += int(u.get("output_tokens") or 0)
            continue
        if typ == "event_msg" and pt == "agent_message":
            last_agent, last_agent_t = str(p.get("message") or ""), t
            continue
        if typ == "response_item" and pt == "message" and p.get("role") == "assistant":
            said = "\n".join(c.get("text", "") for c in p.get("content") or [] if isinstance(c, dict))
            last_agent = said or last_agent
            last_agent_t = t
            # Counted here only: the agent_message event repeats the same words.
            if ABSOLUTELY_RIGHT_RX.search(said):
                session["absolutely_right"] = session.get("absolutely_right", 0) + 1
            if model and not has_usage_records:
                models[model] += 1
            continue
        if typ == "event_msg" and pt == "turn_aborted":
            events.append({"k": "interrupt", "t": t})
            continue
        if typ == "response_item" and pt in ("function_call", "custom_tool_call", "local_shell_call"):
            name = p.get("name") or ("local_shell" if pt == "local_shell_call" else "")
            ev = {"k": "tool", "t": t, "name": name, "add": 0, "rem": 0, "err": False,
                  "by": "settings" if policy == "never" else None, "rejected": False}
            body = p.get("input") if pt == "custom_tool_call" else p.get("arguments")
            if pt == "local_shell_call":
                body = (p.get("action") or {})
            if name == "apply_patch" or (isinstance(body, str) and body.lstrip().startswith("*** Begin Patch")):
                patch = body if isinstance(body, str) else ""
                if not patch.lstrip().startswith("***"):
                    try:
                        patch = json.loads(patch).get("input", "")
                    except (ValueError, AttributeError):
                        pass
                added, removed, added_to_existing, files = _patch_stats(patch)
                ev.update({"name": "apply_patch", "add": len(added), "rem": len(removed), "files": files,
                           "file": files[0] if files else "", "weaken": weakens(added_to_existing, removed)})
                ev["scratch"] = all(is_internal(f) for f in files) if files else False
                ev["sensitive"] = any(is_sensitive(f) for f in files)
                ev["instr"] = any(INSTRUCTION_FILE_RX.search(f) for f in files)
            else:
                cmd = _cmd_from_args(body)
                if cmd:
                    ev["cmd"] = clip(cmd, 300)
                    ev["cls"] = classify_command(cmd, cwd)
                    ev["writes"] = shell_writes(cmd)
                    ev["sandbox"] = sandboxed
                    if weakens_command(cmd, ev["cls"]):
                        ev["weaken"] = True
                elif name in ("spawn_agent", "delegate"):
                    ev["parallel"] = True
            calls[p.get("call_id")] = ev
            events.append(ev)
            continue
        if typ == "response_item" and pt in ("function_call_output", "custom_tool_call_output", "local_shell_call_output"):
            ev = calls.get(p.get("call_id"))
            if ev is None:
                continue
            out, code = _output(p.get("output"))
            if REJECT_RX.search(out[:300]):
                ev["rejected"], ev["by"] = True, "person"
            else:
                ev["err"] = bool(code) if code is not None else False
            continue
    times = [ev["t"] for ev in events if ev.get("t")]
    session["start"] = min(times) if times else None
    session["end"] = max(times) if times else None
    session["subagent_starts"] = []
    session["replies"] = {"models": dict(models), "tokens": tok}
    return session


def read_all(roots: list[str], cutoff: float | None, project_filter: str | None = None):
    sessions = []
    files, _unreadable = rollout_files(roots, cutoff)
    for p in files:
        s = read_session(p, cutoff)
        if s is None:
            continue
        if project_filter and project_filter.lower() not in (s.get("cwd") or "").lower():
            continue
        s["duplicate"] = False
        sessions.append(s)
    return sessions
