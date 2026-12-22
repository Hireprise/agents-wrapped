"""Finds each agent's logs on this computer and reads them, one file per job across worker processes.

A month of heavy Claude Code use is several GB of transcripts; read one by one that takes minutes.
Results match a serial read: Claude Code's subagent and copy handling is the same as pp_claude.read_all.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

import aw_agents
import aw_usage
import pp_claude
import pp_codex


def job_claude(path: str, parent: str | None, cutoff: float | None):
    part = aw_usage.claude_file(path, cutoff, main=parent is None)
    if parent:
        part["sid"] = parent
        return "claude", None, part
    return "claude", pp_claude.read_session(path, cutoff), part


def job_codex(path: str, cutoff: float | None):
    s = pp_codex.read_session(path, cutoff)
    u = aw_usage.codex_file(path, cutoff)
    if s is not None and (u or {}).get("subagent"):
        s["script"] = True
    return "codex", s, u


def job_gemini(path: str, slug: str, parent: str | None, projects: dict, cutoff: float | None):
    s, u = aw_agents.gemini_file(path, slug, parent, projects, cutoff)
    return "other", s, u


def job_antigravity(path: str, cid: str, workspaces: dict, cutoff: float | None):
    s, u = aw_agents.antigravity_file(path, cid, workspaces, cutoff)
    return "other", s, u


def job_many(reader: str, root: str, cutoff: float | None):
    ss, us = getattr(aw_agents, reader)(root, cutoff)
    return "many", ss, us


def size(p: str) -> int:
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


MODE = {"read": None}


def run_jobs(jobs: list[tuple], workers: int) -> list:
    """jobs are (function, args, bytes); the biggest go first so one large file doesn't finish last."""
    jobs = sorted(jobs, key=lambda j: -j[2])
    if workers > 1 and len(jobs) >= 8:
        try:
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(fn, *args) for fn, args, _ in jobs]
                res = [f.result() for f in futs]
            MODE["read"] = f"{workers} worker processes"
            return res
        except Exception as exc:  # noqa: BLE001 - a broken pool (frozen app, no fork/spawn) falls back to reading in this process
            MODE["read"] = f"one process ({type(exc).__name__}: {str(exc)[:160]})"
    else:
        MODE["read"] = "one process"
    return [fn(*args) for fn, args, _ in jobs]


def scan(cutoff: float | None, claude_dir=None, codex_dir=None, gemini_dir=None, antigravity_dir=None,
         skip=(), project: str | None = None, workers: int | None = None) -> tuple[list[dict], list[dict], dict]:
    """(sessions, usage records, sources found) for every agent not in skip."""
    workers = workers or max(1, min((os.cpu_count() or 2) - 1, 8))
    jobs, sources = [], {}
    if "claude-code" not in skip:
        root = pp_claude.find_root(claude_dir)
        if root:
            sources["claude-code"] = root
            jobs += [(job_claude, (p, parent, cutoff), size(p)) for p, parent in aw_usage.claude_files(root, cutoff)]
    if "codex" not in skip:
        roots = pp_codex.find_root(codex_dir)
        files = [os.path.join(d, f) for r in roots for d, _, fs in os.walk(r) for f in fs if f.endswith(".jsonl")]
        files = [p for p in files if not cutoff or os.path.getmtime(p) >= cutoff]
        if files:
            sources["codex"] = roots
            jobs += [(job_codex, (p, cutoff), size(p)) for p in files]
    if "gemini-cli" not in skip:
        root = aw_agents.gemini_root(gemini_dir)
        files = aw_agents.gemini_files(root, cutoff) if root else []
        if files:
            sources["gemini-cli"] = root
            projects = aw_agents.gemini_projects(root)
            jobs += [(job_gemini, (p, slug, parent, projects, cutoff), size(p)) for p, slug, parent in files]
    if "antigravity" not in skip:
        root = aw_agents.antigravity_root(antigravity_dir)
        files = aw_agents.antigravity_files(root, cutoff) if root else []
        if files:
            sources["antigravity"] = root
            ws = aw_agents.antigravity_workspaces(root)
            jobs += [(job_antigravity, (p, cid, ws, cutoff), size(p)) for p, cid in files]
    if "cursor" not in skip:
        user_dir = aw_agents.cursor_user_dir()
        if user_dir:
            sources["cursor"] = user_dir
            jobs.append((job_many, ("cursor_read", user_dir, cutoff), size(os.path.join(user_dir, "globalStorage", "state.vscdb"))))
    if "grok-build" not in skip:
        root = aw_agents.grok_root()
        if root:
            sources["grok-build"] = root
            jobs.append((job_many, ("grok_read", root, cutoff), 1))

    sessions, usage, claude_sessions, parts = [], [], [], []
    for kind, s, u in run_jobs(jobs, workers):
        if kind == "claude":
            parts.append(u)
            if s is not None:
                claude_sessions.append(s)
        elif kind == "many":
            sessions += s
            usage += u
        else:
            if s is not None:
                sessions.append(s)
            if u is not None:
                usage.append(u)
    if parts:
        sessions += claude_post(claude_sessions, parts)
        usage += aw_usage.merge_claude(parts)
    if project:
        sessions = [s for s in sessions if project.lower() in (s.get("cwd") or "").lower()]
        usage = [u for u in usage if project.lower() in (u.get("cwd") or "").lower()]
    for s in sessions:
        s["events"] = [ev for ev in s["events"] if ev.get("t") is not None]
    return sessions, usage, sources


def claude_post(sessions: list[dict], parts: list[dict]) -> list[dict]:
    """What pp_claude.read_all does after reading: subagent start times, copied sessions, edits made by others."""
    starts: dict[str, list[float]] = {}
    sub_edits = []
    for p in parts:
        if p["main"]:
            continue
        if p["first_ts"]:
            starts.setdefault(p["sid"], []).append(p["first_ts"])
        sub_edits += [(t, fp, "sub:" + p["sid"]) for t, fp in p["edits_t"]]
    seen_ids: dict[str, int] = {}
    for s in sessions:
        seen_ids[s["id"]] = seen_ids.get(s["id"], 0) + 1
    sessions.sort(key=lambda s: s.get("file") or "")
    for s in sessions:
        s["subagent_starts"] = starts.get(s["id"], [])
        s["duplicate"] = seen_ids[s["id"]] > 1
    pp_claude.drop_agent_written_own_edits(sessions, sub_edits)
    return sessions
