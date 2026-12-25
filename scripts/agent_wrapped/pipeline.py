"""From a scan to an upload: label turns, cut tasks, score with Pairprint, pick the type and count the cards."""
from __future__ import annotations

import os

from . import stack, world
from .engine import pp_labels, pp_profile, pp_report, pp_tasks
from .engine.pp_common import write_json
from .payload import build, fluency_block, preview, validate
from .persona import pick_type
from .stats import prompts_of, runs_a_team
from .store import out_dir


def analyze(scan_result: dict, chosen: list[str], model_labels: dict | None = None, display_name: str | None = None) -> dict:
    sessions = [s for a in chosen if a in scan_result["agents"] for s in scan_result["agents"][a]["sessions"]]
    if not any(prompts_of(s) for s in sessions):
        return {"error": "No sessions with typed prompts in the last 30 days for the agents chosen."}
    model = model_labels or {}
    older = [s for a in chosen if a in scan_result["agents"] for s in scan_result["agents"][a]["whole"]]
    labels = {**pp_labels.pattern_labels(older), **pp_labels.pattern_labels(sessions), **model}
    tasks = [pp_tasks.analyse(t, labels) for s in sessions for t in pp_tasks.segment(s, labels)]
    in_tasks = [ev["id"] for s in sessions for ev in s["events"] if ev.get("k") == "human"]
    n_model = sum(1 for i in in_tasks if i in model)
    label_stats = {"model": n_model, "pattern": len(in_tasks) - n_model,
                   "model_share_in_tasks": round(n_model / len(in_tasks), 3) if in_tasks else 0.0}
    card, detail = pp_profile.build(sessions, tasks, label_stats)
    prompts = sum(len(prompts_of(s)) for s in sessions)
    persona = pick_type(detail, prompts, len(tasks), "sharpened" if model else "patterns", runs_a_team(sessions))
    fluency = fluency_block(card) if model else None
    payload = build(scan_result, chosen, labels, card, detail, tasks, persona, display_name, fluency)
    return {"payload": payload, "problems": validate(payload), "card": card, "detail": detail, "tasks": tasks,
            "persona": persona, "sessions": sessions, "labels": label_stats}


def write_outputs(result: dict) -> dict:
    """payload.json and its plain-words preview, plus the full local report, which never leaves the machine."""
    d = out_dir()
    paths = {"payload": os.path.join(d, "payload.json"), "preview": os.path.join(d, "preview.txt"),
             "report": os.path.join(d, "report", "report.html"), "report_md": os.path.join(d, "report", "report.md"),
             "scorecard": os.path.join(d, "report", "scorecard.json")}
    write_json(paths["payload"], result["payload"])
    with open(paths["preview"], "w", encoding="utf-8") as fh:
        fh.write(preview(result["payload"]) + "\n")
    report = (result["card"], result["detail"], world.compare(result["sessions"], result["payload"]), stack.build(result["sessions"]))
    os.makedirs(os.path.dirname(paths["report"]), exist_ok=True)
    with open(paths["report"], "w", encoding="utf-8") as fh:
        fh.write(pp_report.render_html(*report))
    with open(paths["report_md"], "w", encoding="utf-8") as fh:
        fh.write(pp_report.render_md(*report))
    write_json(paths["scorecard"], result["card"])
    return paths
