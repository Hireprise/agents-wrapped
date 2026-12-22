#!/usr/bin/env python3
"""Agent Wrapped: a Spotify-Wrapped-style recap of your work with AI coding agents, from the logs on this computer.

  python wrapped.py run      [--days 365] [--out DIR] [--project TEXT] [--open] [--no-render]
  python wrapped.py sharpen  [same options as run]   write turns for the model to label (references/labelling.md)
  python wrapped.py status   [--out DIR]             which label batches are still missing
  python wrapped.py score    [--out DIR] [--open]    rebuild everything with the model's labels
  python wrapped.py demo     [--out DIR]             every type and card with made-up numbers, to check the designs
  python wrapped.py selftest

Standard library only (Python 3.9+). Nothing is sent anywhere; every file is written under --out.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import aw_cards  # noqa: E402
import aw_payload  # noqa: E402
import aw_render  # noqa: E402
import aw_report  # noqa: E402
import aw_scan  # noqa: E402
import aw_stats  # noqa: E402
import aw_usage  # noqa: E402
import aw_world  # noqa: E402
import pp_labels  # noqa: E402

VERSION = "0.2.0"
HERE = os.path.dirname(os.path.abspath(__file__))


def default_out() -> str:
    return os.path.join(os.path.expanduser("~"), "agent-wrapped", datetime.now().strftime("%Y-%m-%d"))


def emit(obj) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def collect(a) -> tuple[list[dict], list[dict], dict]:
    skip = {x.strip() for x in (a.skip or "").split(",") if x.strip()}
    return aw_scan.scan(time.time() - a.days * 86400, a.claude_dir, a.codex_dir, a.gemini_dir, a.antigravity_dir,
                        skip, a.project)


def publish(st: dict, out: str, render: bool, open_it: bool) -> dict:
    fonts = aw_cards.font_css()
    cards = aw_cards.render_cards(st)
    cap = aw_cards.caption(st)
    jobs = []
    for i, (name, card) in enumerate(cards, 1):
        html_path = os.path.join(out, "cards", f"{i:02d}-{name}.html")
        write(html_path, aw_cards.card_page(name, card, fonts))
        jobs.append((html_path, os.path.join(out, "cards", f"{i:02d}-{name}.png")))
    deck = os.path.join(out, "cards", "deck.html")
    write(deck, aw_cards.deck_page(cards, fonts))
    pngs, pdf, browser, note = {}, None, None, None
    if render:
        browser = aw_render.find_browser()
        if browser:
            made, pdf_path = aw_render.render_all(browser, jobs, deck, os.path.join(out, "agent-wrapped-carousel.pdf"))
            for (name, _), (_, png) in zip(cards, jobs):
                if png in made:
                    pngs[name] = os.path.relpath(png, out).replace("\\", "/")
            pdf = os.path.basename(pdf_path) if pdf_path else None
            if len(made) < len(jobs):
                note = f"{len(jobs) - len(made)} of {len(jobs)} PNGs failed to render with {browser}."
        else:
            note = "No Chrome, Edge, Brave or Chromium found, so no PNGs or PDF were made. Set AGENT_WRAPPED_BROWSER to a Chromium browser's path, or screenshot the cards in report.html."
    report = os.path.join(out, "report.html")
    write(report, aw_report.render_report(st, cards, cap, pngs, pdf, fonts))
    write(os.path.join(out, "caption.txt"), cap + "\n")
    if open_it:
        webbrowser.open(Path(os.path.abspath(report)).as_uri())
    res = {"report_html": os.path.abspath(report), "cards_dir": os.path.abspath(os.path.join(out, "cards")), "caption": cap,
           "pngs": len(pngs), "carousel_pdf": os.path.abspath(os.path.join(out, pdf)) if pdf else None, "browser": browser}
    if note:
        res["render_note"] = note
    return res


def headline(st: dict) -> dict:
    t, f = st["type"], st["fun"]
    return {"type": f"The {t['name']}", "type_fit": t["fit"], "secondary": t.get("secondary_name"), "near": t.get("near_name"), "badges": st["badges"],
            "window": f"{st['window']['from']} to {st['window']['to']}", "active_days": st["window"]["active_days"],
            "prompts": st["prompts"], "sessions": st["sessions"], "projects": st["projects"],
            "agents": {a["name"]: round(a["share"], 3) for a in st["agents"]},
            "top_model": st["models"][0]["name"] if st["models"] else None,
            "top_model_share": round(st["models"][0]["share"], 3) if st["models"] else None,
            "output_tokens": st["tokens"].get("output", 0), "lines_added": st["lines"]["added"],
            "top_language": st["lines"]["top_lang"], "peak_hour": st["clock"]["peak_hour"],
            "hours_with_agents": (st.get("time") or {}).get("hours", 0), "hours_a_day": (st.get("time") or {}).get("per_day", 0),
            "longest_streak_days": st["streak"]["longest"], "subagents": f["subagents"], "please": f["please"],
            "thanks": f["thanks"], "top_skill": top_skill(f), "world": world_lines(st)}


def world_lines(st: dict) -> dict:
    """The comparisons with the world, in words, for the agent to lead its summary with."""
    w = st.get("world") or {}
    out = {}
    if "rank" in w:
        out["top_percent"] = f"Top {w['rank']['top']}% of Claude Code developers by daily usage (estimated)"
    if "code" in w:
        out["code"] = w["code"]["sentence"]
    if "team" in w:
        out["team"] = f"As much code a week as {w['team']['developers']} typical developers"
    if "typing" in w:
        out["typing"] = f"{w['typing']['span']} of full-time typing at 52 words a minute"
    if "longest" in w:
        out["longest_run"] = f"{aw_world.duration(w['longest']['seconds'])} on one prompt, longer than 99.9% of Claude Code turns"
    return out


def top_skill(f: dict) -> dict | None:
    """Whether the go-to skill's name is on the fun card and whether it is a well-known one; a private name is worth a word."""
    top = f.get("top_skill")
    if not top:
        return None
    on_card = aw_cards.skill_label(f) is not None and not f.get("top_skill_hidden")
    return {"name": top[0], "runs": top[1], "skills_used": f.get("skills_used", 0), "on_card": on_card,
            "well_known": top[0] in aw_payload.PUBLIC_SKILLS}


COUNTERS = ("replies", "out_by_model", "tokens", "lines_by_ext", "edits_by_ext", "tools", "shell")
NO_LOGS = ("No agent logs found: looked for Claude Code (~/.claude/projects), Codex (~/.codex/sessions), "
           "Gemini CLI (~/.gemini/tmp), Antigravity CLI (~/.gemini/antigravity-cli), Cursor (its state.vscdb) "
           "and Grok Build (~/.grok). Pass --claude-dir, --codex-dir, --gemini-dir or --antigravity-dir.")


def paths(out: str) -> dict:
    return {"work": os.path.join(out, "work"), "batches": os.path.join(out, "label", "batches"),
            "labels": os.path.join(out, "label", "out")}


def save_work(out: str, sessions: list[dict], usage: list[dict], meta: dict) -> None:
    """Sharpen keeps the scan so `score` rebuilds from the same logs the batches came from."""
    d = paths(out)["work"]
    plain = [{k: (sorted(v) if isinstance(v, set) else v) for k, v in u.items()} for u in usage]
    for name, obj in (("sessions", sessions), ("usage", plain), ("meta", meta)):
        write(os.path.join(d, name + ".json"), json.dumps(obj, ensure_ascii=False, default=str))


def load_work(out: str) -> tuple[list[dict], list[dict], dict] | None:
    d = paths(out)["work"]
    try:
        got = [json.load(open(os.path.join(d, n + ".json"), encoding="utf-8")) for n in ("sessions", "usage", "meta")]
    except (OSError, ValueError):
        return None
    sessions, usage, meta = got
    for u in usage:
        for k in COUNTERS:
            u[k] = aw_stats.Counter(u.get(k) or {})
        u["files"] = set(u.get("files") or [])
    return sessions, usage, meta


def finish(st: dict, out: str, sources: dict, a, t0: float) -> dict:
    """Writes stats, payload preview, evaluation, cards and report; the same for run and score."""
    if a.hide_skill:
        st["fun"]["top_skill_hidden"] = True
    payload = aw_payload.build(st, VERSION)
    write(os.path.join(out, "stats.json"), json.dumps(st, indent=1, ensure_ascii=False, default=str))
    write(os.path.join(out, "payload.json"), json.dumps(payload, indent=1, ensure_ascii=False))
    write(os.path.join(out, "evaluation.json"), json.dumps(payload["evaluation"], indent=1, ensure_ascii=False))
    res = {"out": os.path.abspath(out), "sources": sources, "headline": headline(st), **publish(st, out, not a.no_render, a.open)}
    res["payload_preview"] = os.path.abspath(os.path.join(out, "payload.json"))
    res["evaluation"] = evaluation_brief(payload["evaluation"], os.path.join(out, "evaluation.json"))
    res["seconds"] = round(time.time() - t0, 1)
    if aw_scan.MODE["read"]:
        res["read_with"] = aw_scan.MODE["read"]
    warn = []
    if st["sessions"] < 10:
        warn.append(f"Only {st['sessions']} sessions in the window: the type is a rough read.")
    if "claude-code" in sources and st["window"].get("days", 0) > 30:
        warn.append("Claude Code keeps transcripts for cleanupPeriodDays (30 by default), so its cards cover about the last month.")
    if warn:
        res["warnings"] = warn
    return res


def evaluation_brief(ev: dict | None, path: str) -> dict | None:
    if not ev:
        return None
    return {"file": os.path.abspath(path), "method": ev["method"], "level": ev["level"]["value"], "level_name": ev["level"]["name"],
            "subskills": ev["subskills"], "dimensions": {d: v.get("score") for d, v in ev["dimensions"].items()},
            "labelled_share": (ev.get("labels") or {}).get("model_share_in_tasks", 0.0)}


def scan_and_build(a, model_labels: dict | None = None):
    sessions, usage, sources = collect(a)
    if not sources:
        return None, None, {"error": NO_LOGS}
    life = aw_usage.claude_lifetime() if "claude-code" in sources else None
    st = aw_stats.build(sessions, usage, life, a.days, model_labels)
    if st is None:
        return None, None, {"error": f"Found agent logs in {list(sources.values())} but no prompts typed in the last {a.days} days.",
                            "sources": sources}
    return st, (sessions, usage, sources, life), None


def cmd_run(a) -> dict:
    t0 = time.time()
    st, scanned, err = scan_and_build(a)
    if err:
        return err
    return finish(st, a.out, scanned[2], a, t0)


def cmd_sharpen(a) -> dict:
    """Run, then pick up to --max-label-turns typed turns for the model to label, as Pairprint's extract does."""
    t0 = time.time()
    st, scanned, err = scan_and_build(a)
    if err:
        return err
    sessions, usage, sources, life = scanned
    p = paths(a.out)
    save_work(a.out, sessions, usage, {"days": a.days, "lifetime": life, "sources": sources})
    inter = [s for s in sessions if not s.get("script") and any(ev.get("k") == "human" for ev in s["events"])]
    ids = pp_labels.select_for_model(inter, a.max_label_turns)
    batches = pp_labels.write_batches(inter, ids, p["batches"], a.batch_size)
    os.makedirs(p["labels"], exist_ok=True)
    res = finish(st, a.out, sources, a, t0)
    res["sharpen"] = {"turns_to_label": len(ids), "label_batches": [os.path.abspath(b) for b in batches],
                      "label_output_dir": os.path.abspath(p["labels"]),
                      "labelling_guide": os.path.join(os.path.dirname(HERE), "references", "labelling.md"),
                      "then": f"python {os.path.join(HERE, 'wrapped.py')} score --out \"{os.path.abspath(a.out)}\"",
                      "holds_prompt_text": [os.path.abspath(p["work"]), os.path.abspath(os.path.dirname(p["batches"]))]}
    return res


def cmd_status(a) -> dict:
    p = paths(a.out)
    model, problems = pp_labels.load_model_labels(p["labels"])
    st = {"batches": [], "missing": [], "labelled_turns": len(model), "problems": problems[:20]}
    for bp in sorted(os.listdir(p["batches"])) if os.path.isdir(p["batches"]) else []:
        if not bp.startswith("batch_"):
            continue
        with open(os.path.join(p["batches"], bp), encoding="utf-8") as fh:
            ids = [t["id"] for t in json.load(fh).get("turns", [])]
        done = sum(1 for i in ids if i in model)
        st["batches"].append({"batch": bp, "turns": len(ids), "labelled": done})
        if done < len(ids):
            st["missing"].append(os.path.abspath(os.path.join(p["batches"], bp)))
    if not st["batches"]:
        st["error"] = f"No label batches in {os.path.abspath(p['batches'])}: run sharpen first."
    return st


def cmd_score(a) -> dict:
    t0 = time.time()
    got = load_work(a.out)
    if got is None:
        return {"error": f"No saved scan in {os.path.abspath(paths(a.out)['work'])}: run sharpen with the same --out first."}
    sessions, usage, meta = got
    model, problems = pp_labels.load_model_labels(paths(a.out)["labels"])
    st = aw_stats.build(sessions, usage, meta.get("lifetime"), meta.get("days", 365), model)
    if st is None:
        return {"error": "The saved scan has no prompts in it."}
    res = finish(st, a.out, meta.get("sources") or {}, a, t0)
    res["labels"] = {"model_labelled_turns": len(model), "problems": problems[:10]}
    if not model:
        res.setdefault("warnings", []).append("No labels found in label/out, so this is the pattern-only evaluation again.")
    return res


def cmd_demo(a) -> dict:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests"))
    import demo_data  # noqa: E402
    made = {}
    for key in aw_stats.TYPE_ORDER:
        st = demo_data.stats(key)
        made[key] = publish(st, os.path.join(a.out, key), not a.no_render, False)["report_html"]
    return {"out": os.path.abspath(a.out), "reports": made}


def cmd_selftest(_a) -> dict:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests"))
    import selftest  # noqa: E402
    return selftest.run()


def scan_args(sp) -> None:
    sp.add_argument("--days", type=int, default=365, help="window in days (default 365; Claude Code itself keeps ~30)")
    sp.add_argument("--out", default=default_out(), help="output folder (default ~/agent-wrapped/<date>)")
    sp.add_argument("--project", default=None, help="only sessions whose working folder contains this text")
    sp.add_argument("--claude-dir", default=None, help="Claude Code projects folder (default ~/.claude/projects)")
    sp.add_argument("--codex-dir", default=None, help="Codex sessions folder (default ~/.codex/sessions)")
    sp.add_argument("--gemini-dir", default=None, help="Gemini CLI tmp folder (default ~/.gemini/tmp)")
    sp.add_argument("--antigravity-dir", default=None, help="Antigravity CLI folder (default ~/.gemini/antigravity-cli)")
    sp.add_argument("--skip", default="", help="agents to leave out, comma-separated: " + ",".join(aw_stats.AGENT_NAMES))
    out_args(sp)


def out_args(sp) -> None:
    sp.add_argument("--hide-skill", action="store_true", help="keep your go-to skill's name off the fun card")
    sp.add_argument("--no-render", action="store_true", help="skip the PNGs and the PDF")
    sp.add_argument("--open", action="store_true", help="open report.html in the browser")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="agent-wrapped", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    scan_args(sub.add_parser("run"))
    sp = sub.add_parser("sharpen")
    scan_args(sp)
    sp.add_argument("--max-label-turns", type=int, default=300, help="most typed turns to hand the model (default 300)")
    sp.add_argument("--batch-size", type=int, default=50, help="turns per batch file (default 50)")
    sp = sub.add_parser("status")
    sp.add_argument("--out", default=default_out())
    sp = sub.add_parser("score")
    sp.add_argument("--out", default=default_out())
    out_args(sp)
    sp = sub.add_parser("demo")
    sp.add_argument("--out", default=os.path.join(os.path.expanduser("~"), "agent-wrapped", "demo"))
    sp.add_argument("--no-render", action="store_true")
    sub.add_parser("selftest")
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    cmds = {"run": cmd_run, "sharpen": cmd_sharpen, "status": cmd_status, "score": cmd_score, "demo": cmd_demo,
            "selftest": cmd_selftest}
    res = cmds[a.cmd](a)
    emit(res)
    return 1 if isinstance(res, dict) and (res.get("error") or res.get("failed")) else 0


if __name__ == "__main__":
    raise SystemExit(main())
