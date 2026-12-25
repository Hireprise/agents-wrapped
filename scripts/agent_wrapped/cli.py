"""agent-wrapped: your year with AI coding agents, as cards you can share.

  agent-wrapped                         the whole run: count, upload, open your page
  agent-wrapped scan [--agents a,b]     which agents have logs here, as counts
  agent-wrapped build [--agents a,b] [--name NAME] [--sharpened]
                                        write payload.json, preview.txt and the local report; send nothing yet
  agent-wrapped preview                 the last build in plain words
  agent-wrapped quotes candidates|set --pick JSON|clear
                                        your own prompts for the quote card; only the picked ones are sent
  agent-wrapped upload [--open]         send payload.json and get your page (updates it on a re-run)
  agent-wrapped open                    open your page as its owner
  agent-wrapped delete --yes            delete your page
  agent-wrapped sharpen prepare|status  turns for your own agent to label, for a sharper type
  agent-wrapped history status|keep-transcripts --yes|add-ledger-hook --yes
  agent-wrapped selftest

Standard library only. The only network calls are upload and delete, to the Agent Wrapped API.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser

from . import __version__, api, facts, habits, history, pipeline, quotes, scan, store
from .engine import pp_labels
from .engine.pp_common import read_json, write_json
from .payload import coverage_note, from_older_build, history_notes, preview, quirks_note, validate

HERE = os.path.dirname(os.path.abspath(__file__))
# references/ sits beside scripts/ in the skill folder, and inside the package when installed with pip
LABELLING_GUIDE = next((p for p in (os.path.join(os.path.dirname(os.path.dirname(HERE)), "references", "labelling.md"),
                                    os.path.join(HERE, "references", "labelling.md")) if os.path.isfile(p)), "references/labelling.md")


def emit(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def label_dirs() -> dict:
    base = os.path.join(store.home(), "label")
    return {"batches": os.path.join(base, "batches"), "labels": os.path.join(base, "out")}


def parse_agents(text: str | None) -> list[str] | None:
    if not text:
        return None
    got = [a.strip() for a in text.split(",") if a.strip()]
    bad = [a for a in got if a not in scan.AGENTS]
    if bad:
        raise SystemExit(f"Unknown agent {', '.join(bad)}. Use any of: {', '.join(scan.AGENTS)}.")
    return got


def model_labels(sharpened: bool) -> tuple[dict, list[str]]:
    if not sharpened:
        return {}, []
    return pp_labels.load_model_labels(label_dirs()["labels"])


def do_build(agents: list[str] | None, name: str | None, sharpened: bool, quiet: bool = True, found=None) -> dict:
    found = found or scan.scan(agents, progress=None if quiet else lambda m: print(f"  {m}...", flush=True))
    chosen = [a for a in scan.AGENTS if a in found["agents"] and (not agents or a in agents)]
    if not chosen:
        return {"error": "No logs found for " + (", ".join(agents) if agents else "Claude Code, Codex, Cursor, OpenCode, Gemini CLI or Antigravity CLI") + " on this machine."}
    labels, problems = model_labels(sharpened)
    res = pipeline.analyze(found, chosen, labels, name)
    if res.get("error"):
        return res
    paths = pipeline.write_outputs(res)
    write_json(os.path.join(store.out_dir(), "build.json"), {"agents": chosen, "name": name, "sharpened": bool(labels)})
    p = res["payload"]
    ideas = quotes.candidates(res["sessions"])
    quotes.save_candidates(ideas)
    return {"agents": chosen, **habits.title(p), "type": p["type"]["primary"], "secondary": p["type"]["secondary"], "badges": p["badges"],
            "fit": p["type"]["fit"], "thin": res["persona"]["thin"], "basis": p["type"]["basis"], "label_problems": problems[:10], "problems": res["problems"],
            "bytes": len(json.dumps(p, ensure_ascii=False).encode()), "payload": paths["payload"], "preview": paths["preview"],
            "report": paths["report"], "quotes": [q["text"] for q in p["quotes"]], "quote_candidates": ideas,
            "facts": facts.find(res["sessions"], [t for a in chosen for t in found["agents"][a]["year_times"]]),
            "notes": [n for n in [*(found["agents"][a].get("note") for a in chosen), coverage_note(p), *history_notes(p), quirks_note(p)] if n]}


def last_agents() -> list[str] | None:
    p = os.path.join(store.out_dir(), "build.json")
    return read_json(p).get("agents") if os.path.isfile(p) else None


def do_quote_candidates(agents: list[str] | None, limit: int, found=None) -> dict:
    found = found or scan.scan(agents or last_agents())
    chosen = [a for a in scan.AGENTS if a in found["agents"] and (not agents or a in agents)]
    sessions = [s for a in chosen for s in found["agents"][a]["sessions"]]
    got = quotes.candidates(sessions, limit)
    path = quotes.save_candidates(got)
    return {"candidates": got, "saved": path, "kinds": list(quotes.KINDS),
            "note": "These stay on this machine. Only the ones passed to quotes set go on the page, word for word."}


def apply_quotes(chosen: list[dict]) -> dict:
    """Store the picked quotes and put them in the last build's payload, so the next upload carries them."""
    quotes.save_approved(chosen)
    path = os.path.join(store.out_dir(), "payload.json")
    if not os.path.isfile(path):
        return {"quotes": chosen, "payload": None}
    payload = read_json(path)
    payload["quotes"] = quotes.load_approved()
    write_json(path, payload)
    with open(os.path.join(store.out_dir(), "preview.txt"), "w", encoding="utf-8") as fh:
        fh.write(preview(payload) + "\n")
    return {"quotes": payload["quotes"], "payload": path, "problems": validate(payload),
            "bytes": len(json.dumps(payload, ensure_ascii=False).encode())}


def do_quotes_set(pick: str | None) -> dict:
    try:
        picks = json.loads(pick or "[]")
    except ValueError:
        return {"error": 'Pass --pick as JSON, for example [{"id": 3}] or [{"id": 3, "kind": "funniest", "text": "the same words, some cut"}].'}
    if not isinstance(picks, list):
        return {"error": "--pick must be a JSON list."}
    chosen, problems = quotes.approve(picks)
    if problems and not chosen:
        return {"error": "No quote was picked.", "problems": problems}
    return {**apply_quotes(chosen), "skipped": problems}


def do_upload(open_it: bool) -> dict:
    path = os.path.join(store.out_dir(), "payload.json")
    if not os.path.isfile(path):
        return {"error": "Nothing to upload yet. Run build first."}
    payload = read_json(path)
    if from_older_build(payload):
        return {"error": "This build was made by an older Agent Wrapped, so it wasn't sent. Run build again, then upload."}
    problems = validate(payload)
    if problems:
        return {"error": "payload.json doesn't match the contract, so it wasn't sent.", "problems": problems}
    claim = store.load_claim()
    try:
        if claim:
            try:
                got = api.update(claim["slug"], claim["claim_key"], payload)
                got = {**claim, **(got or {}), "claim_key": claim["claim_key"]}
                action = "updated"
            except api.ApiError as e:
                if e.status not in (403, 404):
                    raise
                got, action = api.create(payload), "created"
        else:
            got, action = api.create(payload), "created"
    except api.ApiError as e:
        out = {"error": e.message, "code": e.code, "status": e.status}
        if e.retry_after:
            out["retry_after_seconds"] = e.retry_after
        return out
    entry = {k: got.get(k) for k in ("slug", "claim_key", "url", "owner_url", "version")}
    if not entry.get("owner_url") and entry.get("url"):
        entry["owner_url"] = f"{entry['url']}#key={entry['claim_key']}"
    store.save_claim(entry)
    if open_it and entry.get("owner_url"):
        webbrowser.open(entry["owner_url"])
    # the title on the page, once the server gives one
    title = {"title": got["title"]} if isinstance(got.get("title"), str) else {}
    return {"action": action, "url": entry["url"], "owner_url": entry["owner_url"], "version": entry.get("version"), **title,
            "quotes": [q["text"] for q in payload["quotes"]], "preview": os.path.join(store.out_dir(), "preview.txt"),
            "claim_saved": os.path.join(store.home(), "claim.json")}


def do_delete() -> dict:
    claim = store.load_claim()
    if not claim:
        return {"error": "No page from this machine to delete."}
    try:
        api.delete(claim["slug"], claim["claim_key"])
    except api.ApiError as e:
        if e.status != 404:
            return {"error": e.message, "code": e.code, "status": e.status}
    store.save_claim(None)
    return {"deleted": claim["slug"]}


def do_sharpen_prepare(agents: list[str] | None, max_turns: int, batch_size: int) -> dict:
    found = scan.scan(agents)
    chosen = [a for a in scan.AGENTS if a in found["agents"] and (not agents or a in agents)]
    sessions = [s for a in chosen for s in found["agents"][a]["sessions"]]
    if not sessions:
        return {"error": "No sessions with typed prompts in the last 30 days."}
    d = label_dirs()
    ids = pp_labels.select_for_model(sessions, max_turns)
    batches = pp_labels.write_batches(sessions, ids, d["batches"], batch_size)
    os.makedirs(d["labels"], exist_ok=True)
    for old in os.listdir(d["labels"]):
        if old.startswith("batch_") and old.endswith(".json"):
            os.remove(os.path.join(d["labels"], old))
    return {"turns": len(ids), "label_batches": batches, "label_output_dir": d["labels"], "labelling_guide": LABELLING_GUIDE}


def do_sharpen_status() -> dict:
    d = label_dirs()
    st = pp_labels.batch_status(d["batches"], d["labels"])
    _labels, problems = pp_labels.load_model_labels(d["labels"])
    st["problems"] = problems[:20]
    return st


# The whole run in a terminal. No agent is there to judge the quotes, so the quote card is left out.
def run_all() -> int:
    print(f"Agent Wrapped {__version__}: your year with AI coding agents, as cards you can share.")
    found = scan.scan(progress=lambda m: print(f"  {m}...", flush=True))
    rows = [r for r in scan.summary(found) if r["sessions"] or r["year_prompts"]]
    if not any(r["sessions"] for r in rows):
        print("No Claude Code, Codex, Cursor, OpenCode, Gemini CLI or Antigravity CLI sessions from the last 30 days were found on this machine.")
        return 1
    for r in rows:
        print(f"  {r['label']}: {r['sessions']:,} sessions and {r['prompts']:,} prompts in the last 30 days, {r['year_prompts']:,} prompts this year")
    print("Counting...", flush=True)
    res = do_build([r["agent"] for r in rows], None, False, found=found)
    if res.get("error"):
        print(res["error"])
        return 1
    if res["problems"]:
        print(f"This build doesn't match the contract ({', '.join(res['problems'])}), so it wasn't sent.")
        return 1
    up = do_upload(open_it=True)
    if up.get("error"):
        print(f"Upload failed: {up['error']}")
        return 1
    title = up.get("title") or res["title"]
    print(f"\n{title}" + (f": {res['title_line']}" if res["title_line"] and title == res["title"] else ""))
    print(f"Open this and sign in to save your cards (only for you; it can edit or delete the page): {up['owner_url']}")
    print(f"The link to share: {up['url']}")
    print(f"What was sent, in plain words: {up['preview']}")
    print(f"Your full local report (stays here): {res['report']}")
    for n in res["notes"]:
        print(f"Note: {n}")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="agent-wrapped", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    sp = sub.add_parser("scan")
    sp.add_argument("--agents")
    sp = sub.add_parser("build")
    sp.add_argument("--agents")
    sp.add_argument("--name")
    sp.add_argument("--sharpened", action="store_true", help="use the labels from sharpen")
    sub.add_parser("preview")
    sp = sub.add_parser("quotes")
    sp.add_argument("step", choices=["candidates", "set", "clear"])
    sp.add_argument("--agents")
    sp.add_argument("--limit", type=int, default=12)
    sp.add_argument("--pick", help='JSON list from the candidates, e.g. [{"id": 3}]; an edit may only cut words')
    sp.add_argument("--yes", action="store_true", help=argparse.SUPPRESS)
    sp = sub.add_parser("upload")
    sp.add_argument("--yes", action="store_true", help=argparse.SUPPRESS)
    sp.add_argument("--open", action="store_true")
    sub.add_parser("open")
    sp = sub.add_parser("delete")
    sp.add_argument("--yes", action="store_true")
    sp = sub.add_parser("sharpen")
    sp.add_argument("step", choices=["prepare", "status"])
    sp.add_argument("--agents")
    sp.add_argument("--max-turns", type=int, default=100)
    sp.add_argument("--batch-size", type=int, default=50)
    sp = sub.add_parser("history")
    sp.add_argument("step", choices=["status", "keep-transcripts", "add-ledger-hook"])
    sp.add_argument("--yes", action="store_true")
    sub.add_parser("ledger-append")
    sub.add_parser("selftest")
    a = ap.parse_args(argv)

    if a.cmd is None:
        if sys.stdin.isatty():
            return run_all()
        ap.print_help()
        return 2
    if a.cmd == "scan":
        found = scan.scan(parse_agents(a.agents))
        res = {"window": {"recent_from": found["window"]["recent_from"].isoformat(), "to": found["window"]["end_day"].isoformat(),
                          "year": found["window"]["year"]}, "found": scan.summary(found),
               "not_found": [scan.LABELS[x] for x in scan.AGENTS if x not in found["agents"]]}
    elif a.cmd == "build":
        res = do_build(parse_agents(a.agents), a.name, a.sharpened)
    elif a.cmd == "preview":
        p = os.path.join(store.out_dir(), "payload.json")
        if not os.path.isfile(p):
            res = {"error": "No build yet. Run build first."}
        else:
            print(preview(read_json(p)))
            return 0
    elif a.cmd == "quotes":
        if a.step == "candidates":
            res = do_quote_candidates(parse_agents(a.agents), max(1, min(a.limit, 40)))
        elif a.step == "clear":
            res = apply_quotes([])
        else:
            res = do_quotes_set(a.pick)
    elif a.cmd == "upload":
        res = do_upload(a.open)
    elif a.cmd == "open":
        claim = store.load_claim()
        if claim and claim.get("owner_url"):
            webbrowser.open(claim["owner_url"])
            res = {"opened": claim["url"]}
        else:
            res = {"error": "No page from this machine yet."}
    elif a.cmd == "delete":
        res = do_delete() if a.yes else {"error": "delete needs --yes: it removes the page for good."}
    elif a.cmd == "sharpen":
        res = do_sharpen_prepare(parse_agents(a.agents), a.max_turns, a.batch_size) if a.step == "prepare" else do_sharpen_status()
    elif a.cmd == "history":
        if a.step == "status":
            res = history.status()
        elif not a.yes:
            res = {"error": f"history {a.step} changes {history.settings_path()}; it needs --yes, given only after the developer agrees."}
        else:
            try:
                res = history.keep_transcripts() if a.step == "keep-transcripts" else history.add_ledger_hook()
            except (OSError, ValueError) as e:
                res = {"error": f"Couldn't change {history.settings_path()}: {e}"}
    elif a.cmd == "ledger-append":
        return history.ledger_append(sys.stdin.read())
    else:
        from .engine import selftest
        res = selftest.run()
    emit(res)
    return 1 if isinstance(res, dict) and (res.get("error") or res.get("failed")) else 0
