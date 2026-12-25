"""Read Claude Code transcripts (~/.claude/projects/**/*.jsonl) into Pairprint sessions."""
from __future__ import annotations

import functools
import json
import os
import re
import zlib
from collections import Counter
from datetime import datetime

from .pp_common import (BUILTIN_COMMANDS, EDIT_TOOLS, INSTRUCTION_FILE_RX, MALFORMED, PARALLEL_TOOLS, SHELL_TOOLS,
                        UI_CHECK_TOOL_RX, classify_command, clip, count, is_internal, is_scratch, is_sensitive,
                        parse_ts, patch_counts, runs, weakens, pushes, weakens_command)
from .pp_edits import line_change, note_shell_writes

INJECT_RX = re.compile(r"<(system-reminder|browser_instruction|ide_selection|ide_opened_file|ide_diagnostics|user-prompt-submit-hook|local-command-caveat|command-message|command-name|command-args|local-command-stdout)>.*?</\1>", re.S)
CMD_NAME_RX = re.compile(r"<command-name>\s*(/?[^<\s]+)\s*</command-name>")
CMD_ARGS_RX = re.compile(r"<command-args>(.*?)</command-args>", re.S)
BASH_IN_RX = re.compile(r"<bash-input>(.*?)</bash-input>", re.S)
BASH_ERR_RX = re.compile(r"<bash-stderr>(.*?)</bash-stderr>", re.S)
EXIT_RX = re.compile(r"^\s*(Exit code|exit code:?)\s*([1-9]\d*)", re.M)
# The rows that Claude Code's own statistics count as messages.
MESSAGE_ROWS = ("user", "assistant", "attachment", "system")
REJECT_TEXT = "The user doesn't want to proceed with this tool use"
SAID_RX = re.compile(r"the user said:\s*(.+)$", re.S | re.I)
ANSWER_RX = re.compile(r'"([^"]{1,300})"\s*=\s*"([^"]{1,600})"')
FORMATTER_RX = re.compile(r"git (checkout|switch|pull|merge|rebase|stash|reset|restore|cherry-pick|am)\b|prettier|black\b|ruff format|eslint --fix|gofmt|cargo fmt|npm (i|install|ci)\b|pnpm i|yarn install|sed -i|codemod", re.I)
PERSON_SOURCES = {"user_temporary", "user_permanent", "user", "user_session", "user_always", "user_once", "user_reject"}
# Agent Wrapped's addition: the agent's famous concession, counted per reply and never kept as text.
ABSOLUTELY_RIGHT_RX = re.compile(r"\babsolutely right\b", re.I)
CHECK_INSTRUCTION_RX = re.compile(r"(run|always|must|before (you )?(commit|finish|push|say)|after (each|every|any) (change|edit)).{0,80}\b(tests?|pytest|jest|vitest|lint|typecheck|type-check|tsc|mypy|ruff|eslint|build|check)", re.I | re.S)

_instr_cache: dict[str, tuple[bool, bool]] = {}


def find_root(arg: str | None = None) -> str | None:
    cands = [arg] if arg else []
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    if env:
        cands.append(os.path.join(env, "projects"))
    cands.append(os.path.expanduser("~/.claude/projects"))
    for c in cands:
        if c and os.path.isdir(c):
            return c
    return None


def _mentions_checks(paths: list[str]) -> bool:
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                if CHECK_INSTRUCTION_RX.search(fh.read(200_000)):
                    return True
        except OSError:
            continue
    return False


def standing_check_files(session_file: str | None, tool: str) -> bool:
    """User-level instructions and the project's memory files are standing rules too."""
    home = os.path.expanduser("~")
    files = [os.path.join(home, ".claude", "CLAUDE.md")] if tool == "claude-code" else [os.path.join(home, ".codex", "AGENTS.md")]
    if session_file and tool == "claude-code":
        mem = os.path.join(os.path.dirname(session_file), "memory")
        if os.path.isdir(mem):
            files += [os.path.join(mem, f) for f in os.listdir(mem) if f.endswith(".md")]
    key = "|".join(files)
    if key not in _instr_cache:
        _instr_cache[key] = (True, _mentions_checks(files))
    return _instr_cache[key][1]


def instruction_file(cwd: str) -> tuple[bool, bool]:
    """(repo has an instruction file, that file tells the agent to run checks)."""
    if not cwd:
        return False, False
    if cwd in _instr_cache:
        return _instr_cache[cwd]
    found, checks = False, False
    d = cwd
    home = os.path.normcase(os.path.abspath(os.path.expanduser("~")))
    for _ in range(4):
        if os.path.normcase(os.path.abspath(d)) == home:
            break
        for name in ("CLAUDE.md", "AGENTS.md", "GEMINI.md", ".cursorrules", os.path.join(".github", "copilot-instructions.md"),
                     os.path.join(".claude", "CLAUDE.md"), "CLAUDE.local.md"):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                found = True
                try:
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        if CHECK_INSTRUCTION_RX.search(fh.read(200_000)):
                            checks = True
                except OSError:
                    pass
        if os.path.isdir(os.path.join(d, ".cursor", "rules")):
            found = True
        if os.path.isdir(os.path.join(d, ".git")):
            break
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    _instr_cache[cwd] = (found, checks)
    return found, checks


def _content(content):
    if isinstance(content, str):
        return content, 0, False, []
    texts, imgs, results = [], 0, []
    for b in content or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            texts.append(b.get("text") or "")
        elif t in ("image", "document"):
            imgs += 1
        elif t == "tool_result":
            results.append(b)
    return "\n".join(texts), imgs, bool(results), results


def _result_text(block) -> str:
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    return ""


def _is_human(e) -> bool:
    o = e.get("origin")
    if isinstance(o, dict):
        return o.get("kind") == "human"
    to = e.get("turnOrigin")
    if to is not None:
        return to == "human"
    ps = e.get("promptSource")
    if ps is not None:
        return ps == "typed"
    return True


@functools.lru_cache(maxsize=512)
def custom_skill(name: str, cwd: str | None) -> bool:
    """A skill or command the person wrote or installed themselves: one in their own or the project's .claude folder."""
    name = (name or "").strip().lstrip("/")
    if not name or ":" in name:
        return False
    roots = [os.path.join(os.path.expanduser("~"), ".claude")] + ([os.path.join(cwd, ".claude")] if cwd else [])
    return any(os.path.isfile(os.path.join(r, "skills", name, "SKILL.md")) or os.path.isfile(os.path.join(r, "commands", name + ".md"))
               for r in roots)


def _tool_event(t, block, cwd):
    name = block.get("name") or ""
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    ev = {"k": "tool", "t": t, "name": name, "add": 0, "rem": 0, "err": False, "by": None, "rejected": False}
    if name in SHELL_TOOLS:
        cmd = str(inp.get("command") or "")
        ev["cmd"] = clip(cmd, 300)
        ev["cls"] = classify_command(cmd, cwd)
        if pushes(cmd):
            ev["push"] = True
        if weakens_command(cmd, ev["cls"]):
            ev["weaken"] = True
        note_shell_writes(ev, cmd, cwd)
    elif name in EDIT_TOOLS:
        path = str(inp.get("file_path") or inp.get("notebook_path") or "")
        ev["file"] = path
        ev["scratch"] = is_internal(path)
        ev["sensitive"] = is_sensitive(path)
        ev["instr"] = bool(INSTRUCTION_FILE_RX.search(path))
        if name == "NotebookEdit":
            ev["add"] = len(str(inp.get("new_source") or "").splitlines())
    elif name in PARALLEL_TOOLS:
        ev["parallel"] = True
    elif name == "Skill":
        ev["skill"] = str(inp.get("skill") or inp.get("command") or "")
        ev["skill_custom"] = custom_skill(ev["skill"], cwd)
    elif name == "ExitPlanMode":
        ev["plan"] = True
    elif UI_CHECK_TOOL_RX.search(name):
        ev["cls"] = "build"
        ev["cmd"] = name
    return ev


def _fill_result(ev, block, e):
    text = _result_text(block)
    tur = e.get("toolUseResult")
    pd = e.get("permissionDecision") if isinstance(e.get("permissionDecision"), dict) else {}
    src = pd.get("source")
    if src in PERSON_SOURCES:
        ev["by"] = "person"
    elif src:
        ev["by"] = "settings"
    kind = e.get("toolDenialKind")
    # only at the start of an error: a file the agent reads can quote the same sentence
    if block.get("is_error") and text.startswith(REJECT_TEXT) and (kind in (None, "user-rejected") or src == "user_reject"):
        ev["rejected"] = True
        ev["by"] = "person"
        m = SAID_RX.search(text)
        return ("reject_reason", m.group(1).strip(), "") if m else None
    if kind == "interrupted":
        ev["interrupted"] = True
        return None
    ev["err"] = bool(block.get("is_error")) or bool(EXIT_RX.match(text or ""))
    if e.get("sandboxed"):
        ev["sandbox"] = True
    if isinstance(tur, dict):
        if tur.get("interrupted"):
            ev["interrupted"] = True
        patch = tur.get("structuredPatch")
        if isinstance(patch, list) and patch:
            lines = []
            for h in patch:
                if isinstance(h, dict):
                    lines.extend(h.get("lines") or [])
            a, r, added, removed = patch_counts(lines)
            ev["add"], ev["rem"] = a, r
            ev["weaken"] = ev.get("weaken") or weakens(added, removed)
        elif tur.get("type") == "create" and isinstance(tur.get("content"), str):
            ev["add"] = len(tur["content"].splitlines())
        if tur.get("userModified"):
            ev["user_mod"] = True
        if "plan" in tur and ev.get("name") == "ExitPlanMode":
            ev["plan_ok"] = text.lower().startswith("user has approved")
    elif ev.get("name") == "ExitPlanMode" and text.lower().startswith("user has approved"):
        ev["plan_ok"] = True
    if ev.get("name") == "AskUserQuestion" and not ev["err"]:
        answers = ANSWER_RX.findall(text)
        if answers:
            return ("answer", "\n".join(a.strip() for _, a in answers), "\n".join(q.strip() for q, _ in answers))
    return None


# What a row of an unexpected shape can raise; the file that holds it is left out, and the build goes on.
def note_reply(replies: dict, e: dict) -> None:
    """One assistant reply spans several rows that repeat its usage, so keep the largest value per message id."""
    msg = e.get("message") or {}
    model = msg.get("model")
    if not isinstance(model, str) or model in ("", "<synthetic>"):
        return
    key = msg.get("id") or e.get("requestId") or e.get("uuid")
    u = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
    vals = [count(u.get(k)) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
    have = replies.get(key)
    replies[key] = [model] + ([max(a, b) for a, b in zip(have[1:], vals)] if have else vals)


def note_usage(usage: dict, e: dict, t: float | None) -> None:
    """Every token of one reply, by the rule Claude Code's own statistics use: all four kinds, once per message id, whoever
    started the session. Replies repeat across rows and resumed files, so the largest value per id is kept."""
    msg = e.get("message") if isinstance(e.get("message"), dict) else {}
    model, key, u = msg.get("model"), msg.get("id"), msg.get("usage")
    if t is None or not key or not isinstance(model, str) or model in ("", "<synthetic>") or not isinstance(u, dict):
        return
    n = sum(count(u.get(k)) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    have = usage.get(key)
    if have is None or n > have[2]:
        usage[key] = (t, model, n)


def sum_replies(replies: dict) -> dict:
    """Agent replies by model and their token usage (Agent Wrapped's addition to the reader)."""
    models: Counter = Counter()
    tok = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for model, i, o, cr, cw in replies.values():
        models[model] += 1
        tok["input"] += i
        tok["output"] += o
        tok["cache_read"] += cr
        tok["cache_write"] += cw
    return {"models": dict(models), "tokens": tok}


def _is_copy(e: dict, path: str, owners: dict | None) -> bool:
    """A branched or resumed chat can begin with a copy of every row of the chat it left, ids included, so a row counts
    only in the first file that holds it."""
    uuid = e.get("uuid")
    return owners is not None and isinstance(uuid, str) and owners.setdefault(uuid, path) != path


def read_session(path: str, cutoff: float | None = None, usage: dict | None = None, end: float | None = None,
                 owners: dict | None = None) -> dict | None:
    """One transcript from cutoff on, up to `end`. `usage` collects the tokens of every reply in the file, scripts and earlier days included."""
    rows, bad = [], 0
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                if isinstance(e, dict):
                    rows.append(e)
    except OSError:
        return None
    sid = next((e.get("sessionId") for e in rows if e.get("sessionId")), os.path.splitext(os.path.basename(path))[0])
    cwds = Counter(e.get("cwd") for e in rows if e.get("cwd"))
    cwd = cwds.most_common(1)[0][0] if cwds else ""
    entry = next((e.get("entrypoint") for e in rows if e.get("entrypoint")), None)
    branch = next((e.get("gitBranch") for e in reversed(rows) if e.get("gitBranch")), None)
    session = {"id": sid, "tool": "claude-code", "file": path, "cwd": cwd, "entrypoint": entry, "branch": branch,
               "script": bool(entry and str(entry).startswith("sdk")), "events": [], "bad_lines": bad,
               "integrity": {"out_of_order": 0, "no_request_id": 0, "missing_parent": 0}, "cut": False, "days": set(),
               "messages": Counter()}
    if usage is not None:
        for e in rows:
            if e.get("type") == "assistant":
                note_usage(usage, e, parse_ts(e.get("timestamp")))
    if session["script"]:
        return session
    instr, standing = instruction_file(cwd)
    session["instruction_file"] = instr
    session["standing_checks"] = standing or standing_check_files(path, "claude-code")
    events = session["events"]
    replies: dict[str, list] = {}
    tools: dict[str, dict] = {}
    uuids = {e.get("uuid") for e in rows if e.get("uuid")}
    last_agent_text, last_agent_t, prev_t = "", None, None
    shell_since_human: list[str] = []
    mode = None
    row_no = 0
    pending_bash = None
    session["absolutely_right"] = 0

    def human(t, text, via, raw="", imgs=0, cmd=None, att_file=False, asked="", waited=False):
        # an answer replies to the agent's question, which is the agent's words
        events.append({"k": "human", "t": t, "id": f"{sid[:8]}{zlib.crc32(path.encode()) & 0xffff:04x}-{row_no:05d}", "via": via, "text": text.strip(),
                       "sel": "<ide_selection>" in raw, "open_file": "<ide_opened_file>" in raw, "img": imgs,
                       "att_file": att_file, "cmd": cmd, "mode": mode, "prev_agent": clip((asked or last_agent_text)[-600:], 600),
                       "since_agent": (t - last_agent_t) if (t and last_agent_t) else None, "waited": waited})
        shell_since_human.clear()

    mark, right, copied = 0, 0, False

    def drop_copied():
        # A copied row is still read, since the next prompt answers it, but what it added goes.
        if copied:
            del events[mark:]
            session["absolutely_right"] = right

    for row_no, e in enumerate(rows):
        drop_copied()
        mark, right, copied = len(events), session["absolutely_right"], _is_copy(e, path, owners)
        t = parse_ts(e.get("timestamp"))
        if t is not None:
            if prev_t is not None and t < prev_t - 5:
                session["integrity"]["out_of_order"] += 1
            prev_t = t if prev_t is None else max(prev_t, t)
        if cutoff and t is not None and t < cutoff:
            session["cut"] = session["cut"] or not copied
            continue
        if end and t is not None and t >= end:
            continue
        if t is not None and not copied and e.get("type") in MESSAGE_ROWS:
            on = datetime.fromtimestamp(t).date()
            if e["type"] in ("user", "assistant"):
                session["days"].add(on)
            if not e.get("isSidechain"):
                session["messages"][on] += 1
        pu = e.get("parentUuid")
        if pu and pu not in uuids and not e.get("logicalParentUuid"):
            session["integrity"]["missing_parent"] += 1
        if e.get("type") == "assistant" and not copied:
            note_reply(replies, e)
        if e.get("isSidechain"):
            continue
        typ = e.get("type")
        if e.get("permissionMode"):
            mode = e.get("permissionMode")
        if typ == "assistant":
            msg = e.get("message") or {}
            if not e.get("requestId") and msg.get("model") not in ("<synthetic>", None):
                session["integrity"]["no_request_id"] += 1
            for b in msg.get("content") or []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text"):
                    last_agent_text = b["text"]
                    if ABSOLUTELY_RIGHT_RX.search(b["text"]):
                        session["absolutely_right"] += 1
                elif b.get("type") == "tool_use":
                    ev = _tool_event(t, b, cwd)
                    tools[b.get("id")] = ev
                    events.append(ev)
                    if ev.get("cmd"):
                        shell_since_human.append(ev["cmd"])
            if t:
                last_agent_t = t
        elif typ == "user":
            if e.get("isMeta") or e.get("isCompactSummary") or e.get("isVisibleInTranscriptOnly"):
                continue
            msg = e.get("message") or {}
            text, imgs, has_results, results = _content(msg.get("content"))
            if has_results:
                for b in results:
                    ev = tools.get(b.get("tool_use_id"))
                    if ev is None:
                        continue
                    if t:
                        ev["t_end"] = t
                    got = _fill_result(ev, b, e)
                    if got:
                        human(t, got[1], got[0], raw=got[1], asked=got[2])
                continue
            raw = text
            stripped = raw.strip()
            if stripped.startswith("[Request interrupted by user"):
                events.append({"k": "interrupt", "t": t})
                continue
            m = BASH_IN_RX.search(raw)
            if m:
                cmd = m.group(1).strip()
                pending_bash = {"k": "human_cmd", "t": t, "cmd": clip(cmd, 300), "cls": classify_command(cmd, cwd), "err": False}
                events.append(pending_bash)
                continue
            if "<bash-stdout>" in raw or "<bash-stderr>" in raw:
                if pending_bash is not None:
                    errm = BASH_ERR_RX.search(raw)
                    if errm and errm.group(1).strip():
                        pending_bash["err"] = True
                    pending_bash = None
                continue
            cm = CMD_NAME_RX.search(raw)
            if cm:
                name = cm.group(1) if cm.group(1).startswith("/") else "/" + cm.group(1)
                am = CMD_ARGS_RX.search(raw)
                args = am.group(1).strip() if am else ""
                if name == "/clear":
                    events.append({"k": "clear", "t": t})
                elif name.split(":")[0] not in BUILTIN_COMMANDS:
                    human(t, args, "command", raw=raw, imgs=imgs, cmd=name)
                continue
            if stripped.startswith(("<local-command-stdout>", "<local-command-caveat>", "Caveat:", "<task-notification>",
                                    "This session is being continued from a previous conversation")):
                continue
            if not _is_human(e):
                continue
            clean = INJECT_RX.sub("", raw).strip()
            if not clean and not imgs and "<ide_selection>" not in raw:
                continue
            # typed while the agent worked, and sent once it was done; one it read mid-task is a queued_command below
            human(t, clean, "prompt", raw=raw, imgs=imgs, waited=e.get("promptSource") == "queued")
        elif typ == "attachment":
            a = e.get("attachment") or {}
            at = a.get("type")
            if at == "edited_text_file":
                fn = a.get("filename") or ""
                inside = cwd and fn.lower().replace("\\", "/").startswith(cwd.lower().replace("\\", "/"))
                formatter = any(FORMATTER_RX.search(c or "") for c in shell_since_human)
                if inside and not is_scratch(fn) and not formatter:
                    events.append({"k": "own_edit", "t": t, "file": fn, "instr": bool(INSTRUCTION_FILE_RX.search(fn))})
            elif at == "queued_command":
                o = a.get("origin") if isinstance(a.get("origin"), dict) else {}
                if o.get("kind") == "human" or (not o and a.get("commandMode") == "prompt"):
                    p = a.get("prompt")
                    if isinstance(p, list):
                        p = "\n".join(x.get("text", "") for x in p if isinstance(x, dict))
                    p = INJECT_RX.sub("", str(p or "")).strip()
                    if p:
                        human(t, p, "queued", raw=str(a.get("prompt") or ""))
            elif at == "hook_success":
                ev_name = a.get("hookEvent") or str(a.get("hookName") or "").split(":")[0]
                if ev_name in ("PostToolUse", "PreToolUse", "Stop", "SubagentStop"):
                    events.append({"k": "hook", "t": t, "event": ev_name, "name": clip(str(a.get("hookName") or ""), 80)})
            elif at == "plan_mode":
                events.append({"k": "plan_mode", "t": t})
            elif at == "file" and events and events[-1].get("k") == "human":
                events[-1]["att_file"] = True
        elif typ == "system":
            st = e.get("subtype")
            if st == "compact_boundary":
                events.append({"k": "compact", "t": t})
            elif st == "local_command":
                cr = e.get("commandRun") or {}
                if str(cr.get("command") or "").strip("/") == "clear":
                    events.append({"k": "clear", "t": t})
        elif typ == "pr-link":
            events.append({"k": "pr", "t": t})
    drop_copied()
    for ev in events:
        if ev.get("k") == "human" and ev.get("mode") == "plan":
            ev["plan_mode"] = True
    session["replies"] = sum_replies(replies)
    times = [ev["t"] for ev in events if ev.get("t")]
    session["start"] = min(times) if times else None
    session["end"] = max(times) if times else None
    return session


def _subagent_edit(t: float, block: dict, cwd: str | None, written: dict[str, str]) -> dict | None:
    """A subagent's edit as an event for its parent session. Subagent logs leave out the diff, so the lines come from
    what it asked for; `written` holds its earlier versions of a file, so writing one again counts only what changed."""
    ev = _tool_event(t, block, cwd)
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    if ev["name"] in EDIT_TOOLS:
        path = ev["file"]
        if ev["name"] == "Write":
            pairs = [(written.get(path, ""), str(inp.get("content") or ""))]
            written[path] = pairs[0][1]
        else:
            pairs = [(str(x.get("old_string") or ""), str(x.get("new_string") or ""))
                     for x in (inp.get("edits") if isinstance(inp.get("edits"), list) else [inp]) if isinstance(x, dict)]
        for old, new in pairs if ev["name"] != "NotebookEdit" else []:
            add, rem, added, removed = line_change(old, new)
            ev["add"] += add
            ev["rem"] += rem
            ev["weaken"] = ev.get("weaken") or bool(old and weakens(added, removed))
    elif not ev.get("wrote"):
        return None
    # only its edits belong to the parent: a check or a commit a subagent ran isn't one the person saw
    ev.pop("cls", None)
    if ev.get("wrote"):
        ev.pop("weaken", None)
    ev["sub"] = True
    return ev


def subagent_files(root: str, cutoff: float | None = None, extra: dict | None = None, usage: dict | None = None,
                   skip: frozenset | set = frozenset(), end: float | None = None) -> tuple[dict[str, list[float]], list[tuple[float, str, str]]]:
    """Start time of each subagent transcript per parent session, and every file a subagent edited.

    When `extra` is a dict, it also collects each parent's subagent replies, running spans and edits there; `usage`
    collects the tokens of every reply. Parents in `skip` are left out.
    """
    starts: dict[str, list[float]] = {}
    edits: list[tuple[float, str, str]] = []
    for d, _, fs in os.walk(root):
        if os.path.basename(d) != "subagents":
            continue
        parent = os.path.basename(os.path.dirname(d))
        if parent in skip:
            continue
        for f in fs:
            if not f.endswith(".jsonl"):
                continue
            p = os.path.join(d, f)
            try:
                if cutoff and os.path.getmtime(p) < cutoff:
                    continue
                first, times, calls, written = None, [], {}, {}
                got = extra.setdefault(parent, {"replies": {}, "spans": [], "edits": []}) if extra is not None else None
                replies = got["replies"] if got is not None else None
                with open(p, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        try:
                            e = json.loads(line)
                        except ValueError:
                            continue
                        if not isinstance(e, dict):
                            continue
                        ts = parse_ts(e.get("timestamp"))
                        if end and ts and ts >= end:
                            continue
                        if ts and first is None:
                            first = ts
                        if ts and not (cutoff and ts < cutoff):
                            times.append(ts)
                        if usage is not None and e.get("type") == "assistant":
                            note_usage(usage, e, ts)
                        if replies is not None and e.get("type") == "assistant" and not (cutoff and ts and ts < cutoff):
                            note_reply(replies, e)
                        if e.get("type") == "assistant" and ts:
                            for b in (e.get("message") or {}).get("content") or []:
                                if not (isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in EDIT_TOOLS | SHELL_TOOLS):
                                    continue
                                ev = _subagent_edit(ts, b, e.get("cwd"), written)
                                if ev is None:
                                    continue
                                calls[b.get("id")] = ev
                                edits += [(ts, f, "sub:" + parent) for f in ev.get("files") or [ev.get("file")] if f]
                        elif e.get("type") == "user" and calls:
                            for b in _content((e.get("message") or {}).get("content"))[3]:
                                ev = calls.get(b.get("tool_use_id"))
                                if ev is not None:
                                    _fill_result(ev, b, e)
                if got is not None:
                    got["edits"] += [ev for ev in calls.values() if not (cutoff and ev["t"] < cutoff)]
                if first:
                    starts.setdefault(parent, []).append(first)
                    if extra is not None:
                        extra[parent]["spans"] += runs(times)
            except (OSError, *MALFORMED):
                continue
    return starts, edits


def read_all(root: str, cutoff: float | None, project_filter: str | None = None, usage: dict | None = None,
             done: list[dict] | None = None, end: float | None = None, owners: dict | None = None):
    """Every session from cutoff on, up to `end`.

    `done` is what an earlier call read from a later cutoff. Its sessions that began after that cutoff are whole already,
    so they come back as they are, and only the files that reach further back are read again. `owners`, which file each
    row counts in, is then the same dict for both calls.
    """
    sessions, seen_ids = [], Counter()
    sub_extra: dict = {}
    files = Counter(os.path.splitext(f)[0] for d, _, fs in os.walk(root) if "subagents" not in d.replace("\\", "/").split("/")
                    for f in fs if f.endswith(".jsonl"))
    owners = {} if owners is None else owners
    # A session saved in two folders is read again whole: its subagents' edits belong to only one of the files.
    whole = {s["file"]: s for s in done or [] if not s.get("cut") and files[s["id"]] <= 1}
    subs, sub_edits = subagent_files(root, cutoff, sub_extra, usage, {s["id"] for s in whole.values()}, end)
    for d, dirs, fs in os.walk(root):
        if "subagents" in d.replace("\\", "/").split("/"):
            continue
        for f in fs:
            if not f.endswith(".jsonl"):
                continue
            p = os.path.join(d, f)
            try:
                if cutoff and os.path.getmtime(p) < cutoff:
                    continue
            except OSError:
                continue
            if p in whole:
                sessions.append(whole[p])
                continue
            try:
                s = read_session(p, cutoff, usage, end, owners)
            except MALFORMED:
                continue
            if s is None:
                continue
            if project_filter and project_filter.lower() not in (s.get("cwd") or "").lower():
                continue
            s["subagent_starts"] = subs.get(s["id"], [])
            got = sub_extra.get(s["id"]) or {}
            s["subagent_replies"] = sum_replies(got.get("replies") or {})
            s["subagent_spans"] = got.get("spans") or []
            # taken once, so a session saved in two files doesn't count its subagents' edits twice
            add_subagent_edits(s, got.pop("edits", None) or [])
            seen_ids[s["id"]] += 1
            sessions.append(s)
    if done is not None:
        # the rest only serves the profile, which reads the earlier call's sessions and must find them unchanged
        return sessions
    for s in sessions:
        s["duplicate"] = seen_ids[s["id"]] > 1
    drop_agent_written_own_edits(sessions, sub_edits)
    return sessions


def add_subagent_edits(session: dict, edits: list[dict]) -> None:
    """Put each subagent edit where it happened among the parent's events, so it belongs to the task that asked for it."""
    if not edits or not any(ev.get("k") == "human" for ev in session["events"]):
        return
    out, waiting = [], sorted(edits, key=lambda ev: ev["t"], reverse=True)
    for ev in session["events"]:
        while waiting and ev.get("t") and waiting[-1]["t"] < ev["t"]:
            out.append(waiting.pop())
        out.append(ev)
    session["events"] = out + waiting[::-1]


def _norm(p: str) -> str:
    return (p or "").replace("\\", "/").lower()


def drop_agent_written_own_edits(sessions: list[dict], extra_edits: list[tuple[float, str, str]]) -> None:
    """A file change made by another session, a subagent or the agent's own shell command shows up as edited_text_file
    too; it isn't the person's edit."""
    idx: dict[str, list[tuple[float, str]]] = {}
    for s in sessions:
        for ev in s["events"]:
            if ev.get("k") == "tool" and (ev.get("name") in EDIT_TOOLS or ev.get("wrote")) and ev.get("t"):
                for f in ev.get("files") or [ev.get("file")]:
                    if f:
                        idx.setdefault(_norm(f), []).append((ev.get("t_end") or ev["t"], "shell" if ev.get("wrote") else s["id"]))
    for ts, f, who in extra_edits:
        idx.setdefault(_norm(f), []).append((ts, who))
    for s in sessions:
        kept = []
        for ev in s["events"]:
            if ev.get("k") == "own_edit" and ev.get("t"):
                hits = [1 for ts, who in idx.get(_norm(ev.get("file")), []) if who != s["id"] and ev["t"] - 900 <= ts <= ev["t"] + 5]
                if hits:
                    s.setdefault("dropped_own_edits", 0)
                    s["dropped_own_edits"] += 1
                    continue
            kept.append(ev)
        s["events"] = kept
