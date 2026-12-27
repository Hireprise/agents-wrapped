"""Roll task ratings up into the profile: dimensions, sub-skills, level, archetype, integrity."""
from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime

from .pp_common import (DIM_CODE, DIM_LABEL, DIMENSIONS, LABEL_DEPENDENT, MINIMUM, PROMPT_VERSION, SPEC_VERSION,
                       SUBSKILLS, UNIT, level_word, local_date, mean, median, r_half_up)

CONF = ["low", "medium", "high"]
LEVEL_NAMES = {1: "Reactive", 2: "Guided", 3: "Directing", 4: "Strategic", 5: "Leading"}
PATTERN = {"orchestrator": "delegator", "architect": "pair_programmer", "reviewer": "pair_programmer",
           "investigator": "occasional_lookup", "pair_programmer": "pair_programmer", "delegator": "delegator",
           "autopilot": "autopilot"}
ARCH_LABEL = {"orchestrator": "Orchestrator", "architect": "Architect", "reviewer": "Reviewer", "investigator": "Investigator",
              "pair_programmer": "Pair Programmer", "delegator": "Delegator", "autopilot": "Autopilot"}
ARCH_BLURB = {
    "orchestrator": "Runs several agents at once with gates and checks around them.",
    "architect": "Plans before the agent edits and sets work up precisely, so few turns are needed.",
    "reviewer": "Keeps the agent on a short leash: checks most batches, rejects and rewrites freely.",
    "investigator": "Uses the agent mostly to understand: asks how and why more than asking for code.",
    "pair_programmer": "Works in many short turns alongside the agent, steering as it goes.",
    "delegator": "Hands over whole tasks in few turns and checks some of what comes back.",
    "autopilot": "Lets the agent drive large changes with little checking.",
}


def _weight(task, dim):
    size = task["size"]
    if dim == "planning":
        return task["weight"] if size in ("C2", "C3") else 0
    if dim in ("delegation", "steering", "verification"):
        return task["weight"] if size in ("C1", "C2", "C3") else 0
    return task["weight"]


def shrink(pairs):
    n_eff = sum(w for w, _ in pairs)
    if n_eff <= 0:
        return None, None, 0
    raw = sum(w * s for w, s in pairs) / n_eff
    adj = (n_eff * raw + 3 * 2) / (n_eff + 3)
    return r_half_up(25 * adj), raw, n_eff


def _confidence(n, minimum, steps):
    if n >= 3 * minimum:
        c = 2
    elif n >= 1.5 * minimum:
        c = 1
    else:
        c = 0
    return CONF[max(0, c - steps)]


def _fit_ge(x, t, rng, width=0.1):
    if x is None:
        return 0.0
    m = width * rng
    return max(0.0, min(1.0, (x - (t - m)) / (2 * m)))


def _fit_le(x, t, rng, width=0.1):
    if x is None:
        return 0.0
    m = width * rng
    return max(0.0, min(1.0, ((t + m) - x) / (2 * m)))


def orchestration(sessions, tasks):
    instr_edits, workflow_uses, hook_sessions, par_days = 0, Counter(), 0, set()
    spans = []
    for s in sessions:
        humans = [ev["t"] for ev in s["events"] if ev.get("k") == "human" and ev.get("t")]
        if humans:
            spans.append((min(humans), max(humans), (s.get("cwd") or "").lower()))
        hooked = False
        for ev in s["events"]:
            k = ev.get("k")
            if (k == "tool" and ev.get("instr") and not ev.get("rejected") and not ev.get("err")) or (k == "own_edit" and ev.get("instr")):
                instr_edits += 1
            if k == "human" and ev.get("via") == "command" and ev.get("cmd"):
                workflow_uses[ev["cmd"]] += 1
            if k == "tool" and ev.get("skill") and ev.get("skill_custom"):
                workflow_uses["skill:" + ev["skill"]] += 1
            if k == "hook":
                hooked = True
            if k == "tool" and ev.get("parallel") and ev.get("t"):
                par_days.add(local_date(ev["t"]))
        hook_sessions += hooked
        for ts in s.get("subagent_starts") or []:
            par_days.add(local_date(ts))
    spans.sort()
    for i, (a0, a1, ac) in enumerate(spans):
        for b0, b1, bc in spans[i + 1:]:
            if b0 > a1:
                break
            if ac != bc and min(a1, b1) - max(a0, b0) >= 600:
                par_days.add(local_date(max(a0, b0)))
    flags = {"instructions": instr_edits > 0, "workflows": sum(workflow_uses.values()) >= 3,
             "gates": hook_sessions >= 2, "parallel": len(par_days) >= 3}
    pts = sum(flags.values())
    par_tasks = [t for t in tasks if t.get("parallel") and "verification" in t["scores"]]
    par_v = mean([t["scores"]["verification"] for t in par_tasks])
    par_ok = par_v is not None and par_v >= 3
    if pts == 4 and par_ok:
        sc = 4
    elif pts >= 3 and (par_ok or not flags["parallel"]):
        sc = 3
    elif pts >= 2:
        sc = 2
    else:
        sc = pts
    return sc, {"flags": flags, "instruction_edits": instr_edits, "workflow_uses": sum(workflow_uses.values()),
                "top_workflows": [w for w, _ in workflow_uses.most_common(5)], "hook_sessions": hook_sessions,
                "parallel_days": len(par_days), "parallel_tasks_verification": round(par_v, 2) if par_v is not None else None}


def measures(tasks, x_points, ctx_score, steer_score):
    H = sum(t["humans"] for t in tasks) or 1
    work = [t for t in tasks if t["size"] in ("C1", "C2", "C3")]
    big = [t for t in tasks if t["size"] in ("C2", "C3")]
    a1 = min(1.0, math.log2(1 + sum(t["tool_calls"] for t in tasks) / H) / math.log2(41))
    lines = sum(t["lines"] for t in tasks)
    # a tool that logs no line counts leaves this part out; it doesn't score zero
    a2 = None if not lines and any(t.get("unsized") for t in tasks) else min(1.0, lines / H / 200)
    dp, ds = sum(t["decided_person"] for t in tasks), sum(t["decided_settings"] for t in tasks)
    a3 = ds / (dp + ds) if dp + ds else None
    A = mean([a1, a2, a3])
    nb = sum(t["batches"] for t in work)
    O = sum(t["covered_batches"] for t in work) / nb if nb else None
    nbb = sum(t["batches"] for t in big)
    O_big = sum(t["covered_batches"] for t in big) / nbb if nbb else None
    P = sum(1 for t in big if t.get("planned")) / len(big) if big else None
    Qt = sum(t["asked_turns"] for t in tasks) / H
    # no edits isn't enough: a push, a deploy or a test run leaves none either
    Qtasks = sum(1 for t in tasks if t["size"] == "Q" and t["asked_turns"]) / len(tasks) if tasks else None
    T = median([t["humans"] for t in work])
    RO = (sum(t["rejections"] + t["own_edits"] for t in work) / nb) if nb else None
    weak_or_loop = any(t.get("weak_accepted") or any(e["max_loop"] >= 4 for e in t.get("episodes") or []) for t in tasks)
    m = {"A": A, "A_parts": [a1, a2, a3], "O": O, "O_big": O_big, "P": P, "Q_turns": Qt, "Q_tasks": Qtasks, "T": T,
         "X": x_points, "RO": RO, "context": ctx_score, "steering": steer_score, "weak_or_loop": weak_or_loop}
    return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in m.items()}


SECOND_NEAR = 0.5


def rank_types(fit: dict, near: dict, names: list[str]) -> tuple[str, str | None]:
    """The closest type, always, and a second one when the person leans that way on everything that describes it.

    Fit (the weakest condition) decides. Where fits tie, as when nothing fits in full, `near` does: (average, weakest)
    of the same conditions scored three times as gradually, so a small change in a number can't make a type vanish.
    """
    order = sorted(names, key=lambda k: (-fit[k], -near[k][0], names.index(k)))
    # in the same order, or a type whose fit is 0 could be named ahead of one that nearly fits
    return order[0], next((k for k in order[1:] if near[k][1] > 0 and near[k][0] >= SECOND_NEAR), None)


def _conditions(m, w):
    return {
        "orchestrator": [_fit_ge(m["A"], .6, 1, w), _fit_ge(m["O"], .6, 1, w), _fit_ge(m["X"], 2, 4, w)],
        "architect": [_fit_ge(m["P"], .6, 1, w), _fit_ge(m["context"], 75, 100, w), _fit_le(m["T"], 4, 10, w)],
        "reviewer": [_fit_ge(m["O"], .75, 1, w), _fit_le(m["A"], .6, 1, w), _fit_ge(m["RO"], .25, 1, w)],
        "investigator": [_fit_ge(m["Q_turns"], .3, 1, w), _fit_ge(m["Q_tasks"], .4, 1, w)],
        "pair_programmer": [_fit_ge(m["T"], 6, 10, w), _fit_ge(m["A"], .3, 1, w), _fit_le(m["A"], .6, 1, w), _fit_ge(m["steering"], 55, 100, w)],
        "delegator": [_fit_ge(m["A"], .6, 1, w), _fit_le(m["T"], 3, 10, w), _fit_ge(m["O"], .35, 1, w), _fit_le(m["O"], .6, 1, w)],
        "autopilot": [_fit_ge(m["A"], .6, 1, w), _fit_le(m["O_big"], .35, 1, w), 1.0 if m["weak_or_loop"] else 0.0],
    }


def archetypes(m):
    fit = {k: round(min(v), 2) for k, v in _conditions(m, 0.1).items()}
    near = {k: (round(mean(v), 3), round(min(v), 3)) for k, v in _conditions(m, 0.3).items()}
    first, second = rank_types(fit, near, [k for k in fit if k != "autopilot"])
    out = {"fits": fit, "near": near, "primary": first, "fit": fit[first],
           "secondary": second, "fit_2": fit[second] if second else None,
           "autopilot_private": fit["autopilot"] >= 0.5}
    out["pattern"] = PATTERN.get(out["primary"]) if out["primary"] else None
    return out


def integrity(sessions, tasks):
    pasted = sum(1 for t in tasks if t.get("pasted_opening"))
    cadence, steady, broken, dup = 0, 0, 0, 0
    interactive = [s for s in sessions if any(ev.get("k") == "human" for ev in s["events"])]
    for s in interactive:
        ts = sorted(ev["t"] for ev in s["events"] if ev.get("k") == "human" and ev.get("via") == "prompt" and ev.get("t"))
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        if len(gaps) >= 19:
            mu = statistics.mean(gaps)
            if mu > 0 and statistics.pstdev(gaps) / mu < 0.2:
                cadence += 1
        if len(ts) >= 20 and ts[-1] - ts[0] >= 3 * 3600 and max(gaps or [0]) <= 600:
            steady += 1
        g = s.get("integrity") or {}
        if g.get("missing_parent", 0) > 3:
            broken += 1
        dup += bool(s.get("duplicate"))
    n = max(1, len(interactive))
    conf, reasons = 1.0, []
    if pasted:
        conf -= min(0.35, 0.07 * pasted)
        reasons.append(f"{pasted} likely-pasted opening{'s' if pasted != 1 else ''}")
    flags = {"cadence": cadence / n > 0.1, "broken": broken / n > 0.05, "duplicate": dup > 0, "pasted": pasted > 0}
    if flags["cadence"]:
        conf -= 0.15
        reasons.append(f"{cadence} session{'s' if cadence != 1 else ''} with machine-regular turn timing")
    if flags["broken"]:
        conf -= 0.1
        reasons.append(f"{broken} session{'s' if broken != 1 else ''} with a broken record (entries missing from the chain)")
    if flags["duplicate"]:
        conf -= 0.1
        reasons.append(f"{dup} session files share an id with another file")
    return {"confidence": round(max(0.0, conf), 2), "reasons": reasons, "pasted_openings": pasted,
            "cadence_sessions": cadence, "steady_3h_sessions": steady, "broken_sessions": broken, "duplicate_sessions": dup,
            "flags": flags}


def _drivers(dim, rated, extra):
    d = {}
    if not rated:
        return d
    if dim == "context":
        work = [t for t in rated if t["size"] in ("C1", "C2", "C3")]
        for p in ("names_target", "states_constraint", "states_done", "gives_evidence", "points_to_material"):
            d[p] = round(sum(1 for t in work if p in t.get("context_points", [])) / len(work), 2) if work else None
        big = [t for t in rated if t["size"] in ("C2", "C3")]
        d["big_full_marks"] = round(sum(1 for t in big if t["scores"]["context"] == 4) / len(big), 2) if big else None
    elif dim == "planning":
        d["planned"] = round(sum(1 for t in rated if t.get("planned")) / len(rated), 2)
    elif dim == "delegation":
        d["median_span"] = median([t.get("unreviewed_span") for t in rated])
        d["over_allowed"] = round(sum(1 for t in rated if t.get("unreviewed_span", 0) > t.get("allowed_span", 1)) / len(rated), 2)
        d["uncovered_risky_tasks"] = sum(1 for t in rated if t.get("uncovered_risky"))
        d["examples"] = list(dict.fromkeys(x for t in rated for x in t.get("uncovered_risky", [])))[:4]
    elif dim == "steering":
        d["specific_share"] = round(mean([t.get("specific_share") for t in rated]) or 0, 2)
        d["followups"] = sum(t.get("followups", 0) for t in rated)
    elif dim == "verification":
        d["batches_covered"] = round(mean([t.get("v") for t in rated]) or 0, 2)
        d["last_batch_checked"] = round(sum(1 for t in rated if t.get("last_checked")) / len(rated), 2)
        d["person_started_run"] = round(sum(1 for t in rated if t.get("person_run")) / len(rated), 2)
        kinds = Counter(k for t in rated for k in t.get("check_kinds", []))
        d["check_kinds"] = dict(kinds.most_common())
    elif dim == "recovery":
        eps = extra
        d["episodes"] = len(eps)
        d["fixed"] = sum(1 for e in eps if e["status"] == "fixed")
        d["abandoned"] = sum(1 for e in eps if e["status"] == "abandoned")
        d["diagnosed"] = sum(1 for e in eps if e["diagnosed"])
        d["loops_2_plus"] = sum(1 for e in eps if e["max_loop"] >= 2)
        d["weakened_accepted"] = sum(1 for e in eps if e["weak_accepted"])
    elif dim == "ownership":
        d.update(Counter(t.get("ownership_basis", "?") for t in rated))
    return d


def build(sessions, tasks, label_stats, now=None):
    now = now or datetime.now()
    interactive = [s for s in sessions if not s.get("script") and any(ev.get("k") == "human" for ev in s["events"])]
    integ = integrity(interactive, tasks)
    model_share = label_stats.get("model_share_in_tasks", 0.0)
    base_steps = int(integ["flags"]["cadence"]) + int(integ["flags"]["broken"])
    dims, details = {}, {}
    x_score, orch = orchestration(interactive, tasks)
    for dim in DIMENSIONS:
        steps = base_steps + (1 if dim in LABEL_DEPENDENT and model_share < 0.5 else 0) + (1 if dim == "context" and integ["flags"]["pasted"] else 0)
        if dim == "orchestration":
            n = len(interactive)
            ok = n >= MINIMUM[dim]
            dims[dim] = {"score": 25 * x_score if ok else None, "points": x_score, "sessions": n,
                         "confidence": _confidence(n, MINIMUM[dim], steps) if ok else None}
            details[dim] = orch
        elif dim == "recovery":
            eps = [e for t in tasks for e in t.get("episodes") or []]
            ok = len(eps) >= MINIMUM[dim]
            score, raw, _ = shrink([(1, e["score"]) for e in eps])
            dims[dim] = {"score": score if ok else None, "raw": round(raw, 2) if raw is not None else None,
                         "episodes": len(eps), "confidence": _confidence(len(eps), MINIMUM[dim], steps) if ok else None}
            details[dim] = _drivers(dim, eps, eps)
        else:
            rated = [t for t in tasks if dim in t["scores"] and _weight(t, dim) > 0]
            pairs = [(_weight(t, dim), t["scores"][dim]) for t in rated]
            ok = len(rated) >= MINIMUM[dim]
            if dim == "delegation":
                ok = ok and sum(1 for t in rated if t["size"] in ("C2", "C3")) >= 2
            score, raw, _ = shrink(pairs)
            dims[dim] = {"score": score if ok else None, "raw": round(raw, 2) if raw is not None else None,
                         "tasks": len(rated), "confidence": _confidence(len(rated), MINIMUM[dim], steps) if ok else None,
                         "distribution": [sum(1 for t in rated if t["scores"][dim] == k) for k in range(5)]}
            details[dim] = _drivers(dim, rated, None)
        dims[dim]["level"] = level_word(dims[dim]["score"])
        dims[dim]["minimum"] = MINIMUM[dim]
        dims[dim]["unit"] = UNIT.get(dim, "tasks")
    sub = {}
    for name, group in SUBSKILLS.items():
        vals = [dims[d]["score"] / 25 for d in group if dims[d]["score"] is not None]
        sub[name] = round(sum(vals) / len(vals), 1) if vals else None

    lv_tasks = [t for t in tasks if t.get("level")]
    W = sum(t["weight"] for t in lv_tasks)
    level = {"value": None, "name": None, "basis": "fewer than 5 small-or-larger tasks seen", "note": None,
             "distribution": {}}
    if lv_tasks and W:
        dist = {L: round(sum(t["weight"] for t in lv_tasks if t["level"] == L) / W, 3) for L in (1, 2, 3, 4)}
        val = 1
        for L in (4, 3, 2, 1):
            share = sum(t["weight"] for t in lv_tasks if t["level"] >= L) / W
            if share >= 0.6:
                val = L
                break
        share_at = sum(t["weight"] for t in lv_tasks if t["level"] >= val) / W
        note = None
        if val == 4 and sum(1 for t in lv_tasks if t["level"] == 4 and t["size"] in ("C2", "C3")) < 3:
            val, note = 3, "not enough complex work seen for level 4"
            share_at = sum(t["weight"] for t in lv_tasks if t["level"] >= 3) / W
        basis = f"{round(100 * share_at)}% of task weight at L{val} or above"
        if val < 4:
            nxt = sum(t["weight"] for t in lv_tasks if t["level"] >= val + 1) / W
            basis = (f"{round(100 * nxt)}% of task weight at L{val + 1} or above, where L{val + 1} needs 60%" if val == 1
                     else f"{basis}; {round(100 * nxt)}% at L{val + 1} or above, where L{val + 1} needs 60%")
        if len(lv_tasks) >= 5:
            level.update({"value": val, "name": LEVEL_NAMES[val], "basis": basis,
                          "note": note, "distribution": dist,
                          "l5": "needs the Captured tier (live hook capture), which a backfilled report can't reach"})
        else:
            level["early"] = val  # too few tasks for the report to claim, but the upload still sends it

    m = measures(tasks, x_score, dims["context"]["score"], dims["steering"]["score"])
    arch = archetypes(m)
    per_project = []
    by_proj = defaultdict(list)
    for t in tasks:
        by_proj[t["project"]].append(t)
    for proj, pts in sorted(by_proj.items(), key=lambda kv: -sum(t["weight"] for t in kv[1])):
        scored = [t for t in pts if t["weight"] > 0]
        if len(scored) < 5:
            continue
        row = {"project": proj, "tasks": len(scored), "weight": sum(t["weight"] for t in scored), "scores": {}}
        for dim in ("context", "delegation", "verification", "steering"):
            pairs = [(_weight(t, dim), t["scores"][dim]) for t in scored if dim in t["scores"] and _weight(t, dim) > 0]
            row["scores"][dim] = shrink(pairs)[0] if len(pairs) >= 3 else None
        pa = archetypes(measures(pts, x_score, row["scores"]["context"], row["scores"]["steering"]))
        row["archetype"] = pa["primary"]
        row["fit"] = pa["fit"]
        per_project.append(row)

    days = sorted({local_date(ev["t"]) for s in interactive for ev in s["events"] if ev.get("k") == "human" and ev.get("t")})
    tools = sorted({s["tool"] for s in interactive})
    scored_dims = sum(1 for d in DIMENSIONS if dims[d]["score"] is not None)
    publish_ok = len(interactive) >= 15 and len(days) >= 3 and scored_dims >= 5
    evidence = []
    for dim in ("context", "planning", "steering", "verification", "recovery", "ownership"):
        qs = [((t.get("quote_rank") or {}).get(dim, 0), t["weight"], t.get("t") or 0, q, t["session"])
              for t in tasks for q in (t.get("quotes", {}).get(dim) or []) if q]
        seen = set()
        for *_, q, sid in sorted(qs, reverse=True):
            if q in seen or len(seen) >= 3:
                continue
            seen.add(q)
            evidence.append({"dimension": dim, "session": sid[:8], "quote": q})
    card = {
        "spec": SPEC_VERSION, "prompt_version": PROMPT_VERSION, "generated": now.strftime("%Y-%m-%d %H:%M"),
        "window": {"from": days[0] if days else None, "to": days[-1] if days else None, "sessions": len(interactive),
                   "days": len(days), "tools": tools, "tasks": len(tasks),
                   "tasks_by_size": dict(Counter(t["size"] for t in tasks)), "human_turns": sum(t["humans"] for t in tasks)},
        "tier": "self-reported",
        "level": level,
        "archetype": {k: arch[k] for k in ("primary", "fit", "secondary", "fit_2", "pattern")},
        "subskills": sub,
        "dimensions": dims,
        "integrity": {"confidence": integ["confidence"], "reasons": integ["reasons"]},
        "labels": label_stats,
        "publishable": {"ok": publish_ok, "sessions": len(interactive), "days": len(days), "dimensions_scored": scored_dims},
    }
    detail = {"drivers": details, "archetype": {**arch, "measures": m}, "per_project": per_project, "integrity": integ, "evidence": evidence,
              "orchestration": orch, "dim_labels": DIM_LABEL, "dim_codes": DIM_CODE}
    return card, detail
