"""Usage per session from each agent's own logs: models, tokens, lines changed, files, tools.

Pairprint's readers (pp_claude, pp_codex) give the person's side: prompts, rejections, interrupts.
This module gives the agent's side, which Pairprint never needed. Every reader returns the same record (see blank).

Claude Code files are read one at a time into a partial (claude_file), which can run in a worker process,
then merged (merge_claude) so a reply or tool result copied into two transcripts is counted once.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter

from pp_common import EDIT_TOOLS, SHELL_TOOLS, is_internal, parse_ts, patch_counts

CLAUDE_SURFACES = {"cli": "Terminal", "claude-vscode": "VS Code", "claude-desktop": "Desktop app",
                   "claude-jetbrains": "JetBrains", "remote": "Web", "claude-web": "Web"}
CODEX_SURFACES = {"cli": "Terminal", "vscode": "VS Code", "chatgpt": "ChatGPT app", "codex_app": "Codex app"}
SKIP_FIRST = {"cd", "export", "set", "source", ".", "pushd", "popd", "sleep", "echo", "true", "env", "sudo", "time", "nohup"}
SPLIT_RX = re.compile(r"&&|\|\||;|\|")
ASSIGN_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SCRATCH_RX = re.compile(r"([\\/](temp|tmp)[\\/]|appdata[\\/]local[\\/]temp|scratchpad)", re.I)


def blank(agent: str, sid: str, cwd: str = "", surface: str | None = None) -> dict:
    return {"agent": agent, "session": sid, "cwd": cwd, "surface": surface, "script": False,
            "replies": Counter(), "out_by_model": Counter(), "tokens": Counter(),
            "added": 0, "removed": 0, "lines_by_ext": Counter(), "edits_by_ext": Counter(), "files": set(),
            "tools": Counter(), "shell": Counter(), "first": None, "last": None}


def ext_of(path: str) -> str:
    base = os.path.basename((path or "").replace("\\", "/")).lower()
    if base in ("dockerfile", "makefile"):
        return base
    return os.path.splitext(base)[1]


def countable(path: str) -> bool:
    """Lines in temp folders, lock files and the agent's own config are not work anyone would claim."""
    return bool(path) and not is_internal(path) and not SCRATCH_RX.search(path)


def shell_word(cmd: str) -> str | None:
    """The program a shell command runs, skipping `cd x &&`, env assignments and paths."""
    for seg in SPLIT_RX.split(cmd or ""):
        words = [w for w in seg.strip().split() if not ASSIGN_RX.match(w)]
        if not words:
            continue
        w = os.path.basename(words[0].strip("\"'`()")).lower()
        if w.endswith(".exe"):
            w = w[:-4]
        if w in ("python3", "py"):
            w = "python"
        if not w or w in SKIP_FIRST or not re.match(r"^[a-z][\w.+-]*$", w):
            continue
        return w
    return None


def seen(rec: dict, t: float | None) -> None:
    if t is None:
        return
    rec["first"] = t if rec["first"] is None else min(rec["first"], t)
    rec["last"] = t if rec["last"] is None else max(rec["last"], t)


def edit(rec: dict, path: str) -> None:
    if not countable(path):
        return
    rec["files"].add(path.replace("\\", "/").lower())
    rec["edits_by_ext"][ext_of(path)] += 1


def lines(rec: dict, path: str, added: int, removed: int) -> None:
    if not countable(path):
        return
    rec["added"] += added
    rec["removed"] += removed
    if added:
        rec["lines_by_ext"][ext_of(path)] += added


def reply(rec: dict, model: str, out: int, inp: int = 0, cache_read: int = 0, cache_write: int = 0) -> None:
    rec["replies"][model or ""] += 1
    rec["out_by_model"][model or ""] += out
    rec["tokens"]["output"] += out
    rec["tokens"]["input"] += inp
    rec["tokens"]["cache_read"] += cache_read
    rec["tokens"]["cache_write"] += cache_write


# ---------- Claude Code ----------

def claude_root(arg: str | None = None) -> str | None:
    cands = [arg] if arg else []
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    if env:
        cands.append(os.path.join(env, "projects"))
    cands.append(os.path.expanduser("~/.claude/projects"))
    return next((c for c in cands if c and os.path.isdir(c)), None)


def claude_files(root: str, cutoff: float | None) -> list[tuple[str, str | None]]:
    """(path, parent session id) for every transcript changed since cutoff; the parent is None for a main transcript."""
    out = []
    for d, _, fs in os.walk(root):
        sub = os.path.basename(d) == "subagents"
        for f in fs:
            if not f.endswith(".jsonl"):
                continue
            p = os.path.join(d, f)
            try:
                if cutoff and os.path.getmtime(p) < cutoff:
                    continue
            except OSError:
                continue
            out.append((p, os.path.basename(os.path.dirname(d)) if sub else None))
    return out


def claude_file(path: str, cutoff: float | None, main: bool) -> dict:
    """One transcript's raw counts, keyed by message and tool ids so the merge can drop copies."""
    part = {"path": path, "main": main, "surface": None, "script": False, "cwd": "", "first_ts": None,
            "msgs": {}, "uses": {}, "results": {}, "edits_t": []}
    msgs, uses, results = part["msgs"], part["uses"], part["results"]
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return part
    with fh:
        for line in fh:
            want_meta = main and (part["surface"] is None or not part["cwd"]) and '"entrypoint"' in line
            # cheap substring tests skip the big lines (file reads, tool output) that hold nothing counted here
            is_asst = '"assistant"' in line
            is_result = '"toolUseResult"' in line and ('"structuredPatch"' in line or '"create"' in line)
            if not (want_meta or is_asst or is_result or (part["first_ts"] is None and '"timestamp"' in line)):
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            t = parse_ts(e.get("timestamp"))
            if part["first_ts"] is None and t:
                part["first_ts"] = t
            if main and part["surface"] is None and e.get("entrypoint"):
                ep = str(e["entrypoint"])
                part["script"] = ep.startswith("sdk")
                part["surface"] = CLAUDE_SURFACES.get(ep, ep)
            if main and not part["cwd"] and e.get("cwd"):
                part["cwd"] = e["cwd"]
            if cutoff and t is not None and t < cutoff:
                continue
            typ = e.get("type")
            if typ == "assistant":
                m = e.get("message") or {}
                model = m.get("model")
                if model and model != "<synthetic>":
                    mid = m.get("id") or e.get("requestId") or e.get("uuid") or f"{path}:{len(msgs)}"
                    u = m.get("usage") if isinstance(m.get("usage"), dict) else {}
                    old = msgs.get(mid)
                    if old is None or (u.get("output_tokens") or 0) >= (old[1].get("output_tokens") or 0):
                        msgs[mid] = (model, {k: u.get(k) for k in ("output_tokens", "input_tokens", "cache_read_input_tokens",
                                                                    "cache_creation_input_tokens")}, t)
                for b in m.get("content") or []:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    name = b.get("name") or ""
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    fp = str(inp.get("file_path") or inp.get("notebook_path") or "") if name in EDIT_TOOLS else ""
                    word = shell_word(str(inp.get("command") or "")) if name in SHELL_TOOLS else None
                    uses[b.get("id") or f"{path}:u{len(uses)}"] = (name, fp, word, t)
                    if fp and t:
                        part["edits_t"].append((t, fp))
            elif typ == "user":
                tur = e.get("toolUseResult")
                if not isinstance(tur, dict):
                    continue
                content = (e.get("message") or {}).get("content")
                tid = next((b.get("tool_use_id") for b in content or [] if isinstance(b, dict) and b.get("type") == "tool_result"), None) \
                    if isinstance(content, list) else None
                fp = str(tur.get("filePath") or (uses.get(tid) or ("", ""))[1] or "")
                patch = tur.get("structuredPatch")
                if isinstance(patch, list) and patch:
                    a, r, _, _ = patch_counts([ln for h in patch if isinstance(h, dict) for ln in h.get("lines") or []])
                elif tur.get("type") == "create" and isinstance(tur.get("content"), str):
                    a, r = len(tur["content"].splitlines()), 0
                else:
                    continue
                results[tid or f"{path}:r{len(results)}"] = (fp, a, r)
    return part


def merge_claude(parts: list[dict]) -> list[dict]:
    """One record per session; a session's subagent transcripts count towards it, and every copy counts once."""
    recs: dict[str, dict] = {}
    seen_msgs, seen_uses, seen_results = set(), set(), set()
    for part in sorted(parts, key=lambda p: (not p["main"], p["path"])):
        sid = part.get("sid") or os.path.splitext(os.path.basename(part["path"]))[0]
        rec = recs.setdefault(sid, blank("claude-code", sid))
        if part["main"]:
            rec["surface"] = rec["surface"] or part["surface"]
            rec["script"] = rec["script"] or part["script"]
            rec["cwd"] = rec["cwd"] or part["cwd"]
        for mid, (model, u, t) in part["msgs"].items():
            if mid in seen_msgs:
                continue
            seen_msgs.add(mid)
            reply(rec, model, int(u.get("output_tokens") or 0), int(u.get("input_tokens") or 0),
                  int(u.get("cache_read_input_tokens") or 0), int(u.get("cache_creation_input_tokens") or 0))
            seen(rec, t)
        for uid, (name, fp, word, _t) in part["uses"].items():
            if uid in seen_uses:
                continue
            seen_uses.add(uid)
            rec["tools"][name] += 1
            if fp:
                edit(rec, fp)
            if word:
                rec["shell"][word] += 1
        for tid, (fp, a, r) in part["results"].items():
            if tid in seen_results:
                continue
            seen_results.add(tid)
            lines(rec, fp, a, r)
    return [r for r in recs.values() if r["first"] is not None]


def claude_usage(root: str, cutoff: float | None) -> list[dict]:
    parts = []
    for p, parent in claude_files(root, cutoff):
        part = claude_file(p, cutoff, main=parent is None)
        if parent:
            part["sid"] = parent
        parts.append(part)
    return merge_claude(parts)


def claude_lifetime() -> dict | None:
    """Counters Claude Code keeps in ~/.claude.json for as long as it's installed; transcripts don't last that long."""
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    cands = ([os.path.join(env, ".claude.json")] if env else []) + [os.path.expanduser("~/.claude.json")]
    for p in cands:
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        first = parse_ts(d.get("firstStartTime") or d.get("claudeCodeFirstTokenDate"))
        out = {"first_use": first, "launches": d.get("numStartups"), "projects": len(d.get("projects") or {}),
               "queued": d.get("promptQueueUseCount")}
        return {k: v for k, v in out.items() if v not in (None, 0)} or None
    return None


# ---------- Codex ----------

def codex_source(meta: dict) -> tuple[str | None, bool, bool]:
    """(surface, is a script, is a subagent) from session_meta.source and originator."""
    src, orig = meta.get("source"), str(meta.get("originator") or "").lower()
    if isinstance(src, dict):
        if "subagent" in src:
            return None, False, True
        src = str(next(iter(src.values()), "") if src else "")
    src = str(src or "").lower()
    if src in ("exec", "mcp") or "exec" in orig or "sdk" in orig:
        return None, True, False
    if not src:
        src = "vscode" if "vscode" in orig else "cli" if orig.startswith("codex_cli") else ""
    return CODEX_SURFACES.get(src, src.title() if src else None), False, False


def codex_file(path: str, cutoff: float | None) -> dict | None:
    """One rollout's usage. Exact per-reply tokens come from token_usage_record; older builds only keep a running total."""
    import pp_codex
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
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
    surface, script, subagent = codex_source(meta)
    sid = str(meta.get("id") or meta.get("session_id") or os.path.splitext(os.path.basename(path))[0])
    rec = blank("codex", sid, meta.get("cwd") or "", surface)
    rec["script"], rec["subagent"] = script, subagent
    model, records, by_resp = "", 0, set()
    last_total, last_tot, fallback = 0, None, Counter()
    for r in rows:
        t = parse_ts(r.get("timestamp"))
        p = r.get("payload") or {}
        typ, pt = r.get("type"), p.get("type")
        if typ == "turn_context":
            model = p.get("model") or model
            continue
        if cutoff and t is not None and t < cutoff:
            continue
        if typ == "token_usage_record":
            rid = p.get("response_id") or f"r{records}"
            if rid in by_resp:
                continue
            by_resp.add(rid)
            records += 1
            u = p.get("usage") or {}
            cached = int(u.get("cached_input_tokens") or 0)
            reply(rec, p.get("model") or model, int(u.get("output_tokens") or 0),
                  max(0, int(u.get("input_tokens") or 0) - cached), cached, int(u.get("cache_write_input_tokens") or 0))
            seen(rec, t)
            continue
        if typ == "event_msg" and pt == "token_count":
            info = p.get("info") or {}
            tot = info.get("total_token_usage") if isinstance(info, dict) else None
            if isinstance(tot, dict):
                cur = int(tot.get("total_tokens") or 0)
                # token_count repeats; a rise in the running total marks one more reply
                if cur > last_total:
                    fallback[model or ""] += 1
                    last_total, last_tot = cur, tot
                    seen(rec, t)
            continue
        if typ == "response_item" and pt in ("function_call", "custom_tool_call", "local_shell_call"):
            name = p.get("name") or ("local_shell" if pt == "local_shell_call" else "")
            body = p.get("input") if pt == "custom_tool_call" else p.get("arguments")
            if pt == "local_shell_call":
                body = p.get("action") or {}
            seen(rec, t)
            if name == "apply_patch" or (isinstance(body, str) and body.lstrip().startswith("*** Begin Patch")):
                patch = body if isinstance(body, str) else ""
                if not patch.lstrip().startswith("***"):
                    try:
                        patch = json.loads(patch).get("input", "")
                    except (ValueError, AttributeError):
                        pass
                rec["tools"]["apply_patch"] += 1
                added, removed, _, files = pp_codex._patch_stats(patch)
                for f in files:
                    edit(rec, f)
                if files:
                    lines(rec, files[0], len(added), len(removed))
                continue
            rec["tools"][name] += 1
            w = shell_word(pp_codex._cmd_from_args(body))
            if w:
                rec["shell"][w] += 1
    if not records and last_tot:
        cached = int(last_tot.get("cached_input_tokens") or 0)
        rec["tokens"].update({"output": int(last_tot.get("output_tokens") or 0),
                              "input": max(0, int(last_tot.get("input_tokens") or 0) - cached), "cache_read": cached})
        n = sum(fallback.values())
        for m, v in fallback.items():
            rec["replies"][m] += v
            rec["out_by_model"][m] += round(rec["tokens"]["output"] * v / n)
    return rec if rec["first"] is not None else None
