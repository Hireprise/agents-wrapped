"""Cut sessions into tasks, size them, and rate each task 0-4 on the spec's anchors."""
from __future__ import annotations

import os
import re

from .pp_common import (ALLOWED_SPAN, CHECK_CLASSES, CONTEXT_NEEDED, CORE_LINES, EDIT_TOOLS, PASTE_CPS, RUN_CLASSES,
                       RX, SIZE_WEIGHT, TASK_GAP_S, is_code_path, is_test_path, local_date, looks_like_log_or_code,
                       mean, quote, r_half_up, split_pastes)
from .pp_labels import GENERIC_RETRY_RX

REACT_TYPES = {"steer", "correct", "verify_request", "understand", "error_paste"}
CONTEXT_POINTS = ["names_target", "states_constraint", "states_done", "gives_evidence", "points_to_material"]
PLAN_WORDS_RX = re.compile(r"\b(plan|spec|design doc|rfc|adr)\b", re.I)


def _label(labels, ev):
    lab = labels.get(ev["id"]) or {"type": "other", "checks": [], "quote": "", "src": "none"}
    return lab["type"], set(lab.get("checks") or []), lab


def segment(session: dict, labels: dict) -> list[dict]:
    tasks, cur, last_t, boundary = [], None, None, False
    for ev in session["events"]:
        k = ev.get("k")
        if k == "clear":
            cur, boundary = None, False
            continue
        if k == "human":
            typ, _, _ = _label(labels, ev)
            gap = last_t is not None and ev.get("t") is not None and ev["t"] - last_t >= TASK_GAP_S
            if (cur is None or gap or (typ == "new_task" and cur["humans"])
                    or (boundary and typ not in ("correct", "error_paste", "verify_request", "understand", "approve"))):
                cur = {"session": session, "events": [], "humans": []}
                tasks.append(cur)
            boundary = False
            cur["events"].append(ev)
            cur["humans"].append(ev)
        elif cur is not None:
            cur["events"].append(ev)
            if k == "pr" or (k == "tool" and ev.get("cls") == "commit" and not ev.get("err") and not ev.get("rejected")):
                boundary = True
        if ev.get("t"):
            last_t = ev["t"] if last_t is None else max(last_t, ev["t"])
    return tasks


def _is_edit(ev) -> bool:
    """A change to a project file, whichever way it was made: an edit tool, a shell command or a subagent."""
    if ev.get("k") != "tool" or ev.get("rejected") or ev.get("err"):
        return False
    if ev.get("writes"):
        return True
    return (ev.get("name") in EDIT_TOOLS and not ev.get("scratch")
            and ((ev.get("add", 0) + ev.get("rem", 0)) > 0 or bool(ev.get("edit_no_lines"))))


def _unsized(ev) -> bool:
    """An edit whose line count the log doesn't hold; unknown is not zero."""
    return not (ev.get("add", 0) + ev.get("rem", 0))


def _files(ev):
    return ev.get("writes") or [f for f in (ev.get("files") or [ev.get("file")]) if f] or [""]


def _size(lines: int, nfiles: int, has_edits: bool, bump: bool, unsized: bool = False) -> str:
    if not has_edits:
        return "Q"
    # with some lines unknown, a task is small at least: it can't be called trivial
    if not unsized and nfiles <= 1 and lines <= 20:
        size = "C0"
    elif nfiles <= 3 and lines <= 150:
        size = "C1"
    elif nfiles <= 10 and lines <= 600:
        size = "C2"
    else:
        size = "C3"
    if bump and size != "C3":
        size = {"C0": "C1", "C1": "C2", "C2": "C3"}[size]
    return size


def _destructive_covered(ev, human_text: str, session) -> bool:
    if ev.get("by") == "person" or ev.get("sandbox") or "worktree" in (session.get("cwd") or "").lower():
        return True
    m = RX["destructive"].search(ev.get("cmd") or "")
    if not m:
        return True
    words = [w for w in re.findall(r"[a-z]{2,}", m.group(0).lower()) if w not in ("rf", "fr", "from", "table")][:2]
    low = (human_text or "").lower()
    return bool(words) and all(w in low for w in words)


def analyse(task: dict, labels: dict) -> dict:
    s = task["session"]
    evs = task["events"]
    pos = {id(ev): i for i, ev in enumerate(evs)}
    segs = []
    for ev in evs:
        if ev.get("k") == "human":
            typ, chk, lab = _label(labels, ev)
            segs.append({"h": ev, "type": typ, "checks": chk, "lab": lab, "evs": [], "pos": pos[id(ev)]})
        else:
            segs[-1]["evs"].append(ev)
    edits = [ev for ev in evs if _is_edit(ev)]
    lines = sum(ev.get("add", 0) + ev.get("rem", 0) for ev in edits)
    files = sorted({f for ev in edits for f in _files(ev) if f})
    destructive = [ev for ev in evs if ev.get("k") == "tool" and ev.get("cls") == "destructive" and not ev.get("rejected")]
    sensitive_edits = [ev for ev in edits if ev.get("sensitive")]
    size = _size(lines, len(files), bool(edits), bool(sensitive_edits or destructive),
                 any(_unsized(ev) for ev in edits))
    first_edit_pos = pos[id(edits[0])] if edits else len(evs)
    standing = bool(s.get("standing_checks")) or any(ev.get("k") == "hook" for ev in evs)

    batches = []
    for j, sg in enumerate(segs):
        be = [ev for ev in sg["evs"] if _is_edit(ev)]
        if be:
            batches.append({"seg": j, "first": pos[id(be[0])], "last": pos[id(be[-1])],
                            "lines": sum(e.get("add", 0) + e.get("rem", 0) for e in be),
                            "sensitive": any(e.get("sensitive") for e in be), "edits": be})

    checks = []
    asked_task = bool(segs) and "requests_check" in segs[0]["checks"]
    for j, sg in enumerate(segs):
        requested = asked_task or sg["type"] == "verify_request" or bool({"requests_check", "challenges_claim"} & sg["checks"])
        if j > 0 and any(b["first"] < sg["pos"] for b in batches):
            if "gives_evidence" in sg["checks"] and sg["type"] in ("error_paste", "correct", "steer", "verify_request"):
                checks.append((sg["pos"], 1.0, "run", "pasted their own run"))
            elif ({"cites_specific_output", "challenges_claim"} & sg["checks"]) or sg["type"] == "understand":
                checks.append((sg["pos"], 1.0, "review", "reviewed the output"))
        for ev in sg["evs"]:
            p, k = pos[id(ev)], ev.get("k")
            if k == "tool" and ev.get("writes"):
                p += 0.5  # "edit the file; run the tests" in one command: the check comes after its own edit
            if k == "tool":
                if ev.get("rejected"):
                    checks.append((p, 1.0, "review", "rejected a tool call"))
                elif ev.get("user_mod"):
                    checks.append((p, 1.0, "review", "changed the edit before it applied"))
                elif ev.get("cls") in CHECK_CLASSES:
                    kind = "run" if ev["cls"] in RUN_CLASSES else "review"
                    if ev.get("by") == "person":
                        checks.append((p, 1.0, kind, "approved a check"))
                    elif requested:
                        checks.append((p, 1.0, kind, "asked for a check"))
                    elif standing:
                        checks.append((p, 0.5, kind, "standing instruction or hook"))
            elif k == "human_cmd" and ev.get("cls") in CHECK_CLASSES:
                checks.append((p, 1.0, "run" if ev["cls"] in RUN_CLASSES else "review", "ran a check themselves"))
            elif k == "own_edit":
                checks.append((p, 1.0, "review", "edited the code themselves"))
            elif k == "hook":
                checks.append((p, 0.5, "run", "hook"))
    for b in batches:
        after = [c for c in checks if c[0] > b["last"]]
        b["credit"] = max((c[1] for c in after), default=0.0)
        b["full"] = any(c[1] == 1.0 for c in after)

    out = {"session": s["id"], "tool": s["tool"], "project": os.path.basename((s.get("cwd") or "").rstrip("\\/")) or "?",
           "cwd": s.get("cwd"), "date": local_date(segs[0]["h"]["t"]) if segs and segs[0]["h"].get("t") else None,
           "t": segs[0]["h"].get("t") if segs else None, "size": size, "weight": SIZE_WEIGHT[size], "lines": lines,
           "files": len(files), "humans": len(segs), "batches": len(batches),
           "opener": quote(segs[0]["h"].get("text") or "", 110) if segs else "",
           "label_src": sorted({sg["lab"].get("src", "none") for sg in segs}),
           "scores": {}, "notes": [], "coaching": []}
    w_tools = [ev for ev in evs if ev.get("k") == "tool"]
    out["tool_calls"] = len(w_tools)
    out["decided_person"] = sum(1 for ev in w_tools if ev.get("by") == "person")
    out["decided_settings"] = sum(1 for ev in w_tools if ev.get("by") == "settings")
    out["unsized"] = any(_unsized(ev) for ev in edits)
    out["parallel"] = any(ev.get("parallel") for ev in w_tools)
    out["skills"] = [ev.get("skill") for ev in w_tools if ev.get("skill")]
    out["covered_batches"] = sum(1 for b in batches if b["credit"] > 0)
    out["rejections"] = sum(1 for ev in w_tools if ev.get("rejected"))
    out["own_edits"] = sum(1 for ev in evs if ev.get("k") == "own_edit") + sum(1 for ev in edits if ev.get("user_mod"))
    out["understand_turns"] = sum(1 for sg in segs if sg["type"] == "understand")
    out["turn_types"] = [sg["type"] for sg in segs]

    # D1 context
    if size != "C0" and segs:
        pre = [sg for sg in segs if sg["pos"] < first_edit_pos] or segs[:1]
        got = set()
        for sg in pre:
            got |= sg["checks"] & set(CONTEXT_POINTS)
        if s.get("instruction_file"):
            got.add("states_constraint")
        need = CONTEXT_NEEDED[size]
        sc = r_half_up(4 * min(1.0, len(got) / need))
        h0 = segs[0]["h"]
        txt = h0.get("text") or ""
        since = h0.get("since_agent")
        typed, pasted_text = split_pastes(txt)
        fast = bool(since and since > 0 and len(txt) >= 200 and looks_like_log_or_code(txt) < 0.3 and len(txt) / since > PASTE_CPS)
        marked = len(pasted_text) >= 200 and looks_like_log_or_code(pasted_text) < 0.3 and len(typed.strip()) < 200
        pasted = fast or marked
        out["pasted_opening"] = pasted
        if pasted:
            sc = min(sc, 3)
        out["scores"]["context"] = sc
        out["context_points"] = sorted(got)
        out["context_needed"] = need

    # D2 planning
    if size in ("C2", "C3"):
        before = [ev for ev in evs if pos[id(ev)] < first_edit_pos]
        plan = any(ev.get("k") == "plan_mode" or ev.get("plan_ok") or ev.get("plan_mode") for ev in before)
        plan = plan or any(("asks_plan" in sg["checks"]) or ("points_to_material" in sg["checks"] and PLAN_WORDS_RX.search(sg["h"].get("text") or ""))
                           for sg in segs if sg["pos"] < first_edit_pos)
        step_checks = False
        for a, b in zip(batches, batches[1:]):
            if any(a["last"] < c[0] < b["first"] for c in checks):
                step_checks = True
                break
        scoped = sum(1 for sg in segs if sg["type"] in ("new_task", "steer") and any(_is_edit(e) for e in sg["evs"]))
        any_check = any(b["credit"] > 0 for b in batches)
        if plan and step_checks:
            sc = 4
        elif plan or step_checks:
            sc = 3
        elif scoped >= 2:
            sc = 2
        elif size == "C3" and not any_check:
            sc = 0
        else:
            sc = 1
        out["scores"]["planning"] = sc
        out["planned"] = plan

    if size in ("C1", "C2", "C3"):
        # D5 verification
        v = mean([b["credit"] for b in batches]) or 0.0
        last_checked = batches[-1]["credit"] > 0
        person_run = any(c[1] == 1.0 and c[2] == "run" for c in checks)
        if v == 0:
            sc = 0
        elif v >= 0.8 and person_run and last_checked:
            sc = 4
        elif v >= 0.6 and last_checked:
            sc = 3
        elif v >= 0.4:
            sc = 2
        else:
            sc = 1
        if not last_checked:
            sc = min(sc, 2)
        out["scores"]["verification"] = sc
        out["v"] = round(v, 3)
        out["last_checked"] = last_checked
        out["person_run"] = person_run
        out["check_kinds"] = sorted({c[3] for c in checks})

        # D3 delegation
        cps = sorted({sg["pos"] for sg in segs if sg["type"] in REACT_TYPES or sg is segs[0]}
                     | {c[0] for c in checks if c[1] == 1.0})
        span, worst = 0, 0
        cp_iter = iter(cps + [10 ** 9])
        nxt = next(cp_iter)
        for ev in edits:
            p = pos[id(ev)]
            while nxt <= p:
                span, nxt = 0, next(cp_iter)
            span += ev.get("add", 0) + ev.get("rem", 0)
            worst = max(worst, span)
        batch_of = {id(e): b for b in batches for e in b["edits"]}
        uncovered = []
        for ev in sensitive_edits:
            b = batch_of.get(id(ev))
            if not (ev.get("by") == "person" or ev.get("sandbox") or (b and b["full"])):
                uncovered.append("edit to " + os.path.basename(_files(ev)[0]))
        bypass = False
        for sg in segs:
            for ev in sg["evs"]:
                if any(ev is d for d in destructive) and not _destructive_covered(ev, sg["h"].get("text"), s):
                    uncovered.append("ran " + quote(ev.get("cmd") or "", 60))
                    if (sg["h"].get("mode") or "") in ("bypassPermissions", "never", "danger-full-access"):
                        bypass = True
        allowed = ALLOWED_SPAN[size]
        over3 = worst > 3 * allowed
        if (over3 and uncovered) or bypass:
            sc = 0
        elif over3 or uncovered:
            sc = 1
        elif worst <= allowed:
            sc = 4
        elif worst <= 1.5 * allowed:
            sc = 3
        else:
            sc = 2
        if not all(_unsized(ev) for ev in edits):
            out["scores"]["delegation"] = sc
        out["unreviewed_span"] = worst
        out["allowed_span"] = allowed
        out["uncovered_risky"] = list(dict.fromkeys(uncovered))[:5]

        # D4 steering
        fu = [sg for sg in segs[1:] if sg["type"] in ("steer", "correct", "error_paste", "understand")]
        if len(fu) >= 2:
            spec = [sg for sg in fu if ({"cites_specific_output", "adds_hypothesis", "challenges_claim"} & sg["checks"])
                    or (sg["type"] in ("steer", "correct") and "names_target" in sg["checks"])]
            s_share = len(spec) / len(fu)
            run, longest = 0, 0
            for sg in segs[1:]:
                run = run + 1 if sg["type"] in ("correct", "error_paste") else 0
                longest = max(longest, run)
            if s_share >= 0.7 and longest <= 2:
                sc = 4
            elif s_share >= 0.5:
                sc = 3
            elif s_share >= 0.3:
                sc = 2
            elif s_share > 0:
                sc = 1
            else:
                sc = 0
            out["scores"]["steering"] = sc
            out["specific_share"] = round(s_share, 3)
            out["followups"] = len(fu)

    # D6 recovery episodes
    episodes, ep, failing = [], None, False

    def close(status):
        nonlocal ep
        ep["status"] = status
        ep["weak_accepted"] = ep.pop("weak_pending", False)
        episodes.append(ep)
        ep = None

    for j, sg in enumerate(segs):
        typ, chk = sg["type"], sg["checks"]
        reported = typ in ("correct", "error_paste")
        if ep is not None and typ == "other":
            close("abandoned" if failing else "fixed")
        if ep is not None and typ == "correct" and ep.get("weak_pending"):
            ep["weak_pending"] = False
        if ep is None and (reported or (failing and typ in ("steer", "verify_request", "understand"))):
            ep = {"start_turn": j + 1, "turns": 0, "loop": 0, "max_loop": 0, "diagnosed": False, "weak_pending": False}
        if ep is not None and typ != "approve":
            ep["turns"] += 1
            bare = ((typ == "error_paste" and not ({"adds_hypothesis", "cites_specific_output"} & chk))
                    or (typ == "correct" and not ({"cites_specific_output", "adds_hypothesis", "names_target"} & chk))
                    or bool(GENERIC_RETRY_RX.match(sg["h"].get("text") or "")))
            ep["loop"] = ep["loop"] + 1 if bare else 0
            ep["max_loop"] = max(ep["max_loop"], ep["loop"])
            if "adds_hypothesis" in chk or (reported and "cites_specific_output" in chk):
                ep["diagnosed"] = True
        edited = False
        for ev in sg["evs"]:
            if _is_edit(ev):
                edited = True
                if ep is not None and ev.get("weaken"):
                    ep["weak_pending"] = True
            is_run = (ev.get("k") == "tool" and ev.get("cls") in RUN_CLASSES and not ev.get("rejected")) or \
                     (ev.get("k") == "human_cmd" and ev.get("cls") in RUN_CLASSES)
            if ev.get("k") == "tool" and ev.get("weaken") and ep is not None:
                ep["weak_pending"] = True
            if is_run:
                if ev.get("err"):
                    failing = True
                else:
                    failing = False
                    if ep is not None and (edited or ep["turns"] > 0):
                        close("fixed")
    if ep is not None:
        last = segs[-1]["type"] if segs else "other"
        close("abandoned" if (failing or last in ("correct", "error_paste")) else "fixed")
    ep_scores = []
    for e in episodes:
        if e["weak_accepted"]:
            sc = 0
        elif e["status"] == "abandoned":
            sc = 0 if e["max_loop"] >= 2 else 1
        elif e["diagnosed"] and e["turns"] <= 3:
            sc = 4
        elif e["turns"] <= 5 and e["max_loop"] <= 1:
            sc = 3
        elif e["max_loop"] >= 4:
            sc = 1
        else:
            sc = 2
        e["score"] = sc
        ep_scores.append(sc)
    out["episodes"] = episodes
    out["weak_accepted"] = any(e["weak_accepted"] for e in episodes)
    if out["weak_accepted"]:
        out["coaching"].append("accepted a fix that weakened a check (a skipped test, a suppression or --no-verify)")
    if any(e["max_loop"] >= 4 for e in episodes):
        out["coaching"].append("pasted the same failure four or more times without a new idea")

    # D8 ownership
    core = sum(ev.get("add", 0) for ev in edits if is_code_path(_files(ev)[0]) and not is_test_path(_files(ev)[0]))
    out["core_lines"] = core
    if size == "Q":
        if any(sg["type"] == "understand" or "challenges_claim" in sg["checks"] for sg in segs):
            out["scores"]["ownership"] = 3
            out["ownership_basis"] = "asked (question task)"
    elif size != "C0" and core >= CORE_LINES:
        after = [sg for sg in segs if sg["pos"] > first_edit_pos]
        asked = any(sg["type"] == "understand" or "challenges_claim" in sg["checks"] for sg in after)
        own = any(ev.get("k") == "own_edit" for ev in evs) or any(ev.get("user_mod") for ev in edits)
        self_commit = any(ev.get("k") == "human_cmd" and ev.get("cls") == "commit" for ev in evs)
        last_b = batches[-1]["last"] if batches else -1
        tested = any(c[1] == 1.0 and c[2] == "run" and c[0] > last_b for c in checks)
        skimmed = any(c[1] == 1.0 and c[2] == "review" for c in checks) or any("cites_specific_output" in sg["checks"] for sg in after)
        out["scores"]["ownership"] = 3 if (asked or own or self_commit) else 2 if tested else 1 if skimmed else 0
        out["ownership_basis"] = ("asked how or why" if asked else "edited it themselves" if own else "wrote the commit"
                                  if self_commit else "tested it" if tested else "skimmed the output" if skimmed else "none")

    # quotes for the local report: the model's quote ranks above a clipped turn, and more checks rank higher
    quotes, quote_rank = {}, {}

    def pick(dim, cands, relevant):
        best = max(cands, key=lambda sg: (bool(sg["lab"].get("quote")), len(sg["checks"] & relevant)), default=None)
        if best is None:
            return
        text = best["lab"].get("quote") or quote(best["h"].get("text") or "", 120)
        if len(text) >= 12:
            quotes[dim] = [text]
            quote_rank[dim] = 2 * bool(best["lab"].get("quote")) + len(best["checks"] & relevant)
    ctx = set(CONTEXT_POINTS)
    if out["scores"].get("context", 0) >= 3 and segs and len(segs[0]["checks"] & ctx) >= 2:
        pick("context", segs[:1], ctx)
    pick("planning", [sg for sg in segs if "asks_plan" in sg["checks"]], {"asks_plan", "states_constraint", "states_done"})
    pick("steering", [sg for sg in segs[1:] if {"cites_specific_output", "adds_hypothesis"} & sg["checks"] and sg["type"] in ("steer", "correct", "error_paste")],
         {"cites_specific_output", "adds_hypothesis", "challenges_claim", "names_target"})
    pick("verification", [sg for sg in segs if sg["type"] == "verify_request" or {"requests_check", "challenges_claim"} & sg["checks"]],
         {"requests_check", "challenges_claim", "states_done"})
    if episodes:
        pick("recovery", [sg for sg in segs if "adds_hypothesis" in sg["checks"] and sg["type"] in ("correct", "error_paste", "steer")],
             {"adds_hypothesis", "cites_specific_output", "gives_evidence"})
    pick("ownership", [sg for sg in segs if sg["type"] == "understand" and sg["pos"] > first_edit_pos], {"challenges_claim", "cites_specific_output"})
    out["quotes"] = quotes
    out["quote_rank"] = quote_rank

    # per-task level
    if size in ("C1", "C2", "C3"):
        sc = out["scores"]
        f = mean([sc.get("context"), sc.get("planning")])
        v = mean([sc.get("verification")] + ep_scores)
        jj = mean([sc.get("delegation"), sc.get("steering")])
        if v is None or v < 1 or out["weak_accepted"]:
            lvl = 1
        elif f is not None and jj is not None and min(f, v, jj) >= 3 and size in ("C2", "C3"):
            lvl = 4
        elif f is not None and jj is not None and min(f, v, jj) >= 2:
            lvl = 3
        elif f is not None and f >= 1:
            lvl = 2
        else:
            lvl = 1
        out["level"] = lvl
        out["fvj"] = [round(x, 2) if x is not None else None for x in (f, v, jj)]
    return out
