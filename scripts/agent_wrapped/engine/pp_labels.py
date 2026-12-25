"""Turn labels: a pattern labeller for every turn, and batch files for the model to label a sample."""
from __future__ import annotations

import glob
import os
import re

from .pp_common import (CHECKS, ERROR_RX, PROMPT_VERSION, TURN_TYPES, clip_middle, compact_pastes,
                       looks_like_log_or_code, read_json, scrub, split_pastes, write_json)
from .pp_edits import is_edit

F = re.I
APPROVE_RX = re.compile(r"^\s*(y|ya|yes|yep|yeah|ok|okay|k|sure|go|go ahead|go on|proceed|continue|carry on|do it|lgtm|looks good|sounds good|approved?|ship it|perfect|great|nice|cool|fine|agreed|please do|yes please|go for it|confirm(ed)?|alright|works|that works|good)\b[\s.!,]*((please|thanks|thank you|now|then|it|that|this|go ahead|do it|proceed|continue|yes)[\s.!,]*)*$", F)
SHIP_RX = re.compile(r"^\s*((ok|okay|thanks|thank you|great|cool|nice|perfect|good|lgtm)[\s,.!]*)+(now )?(commit|push|ship|merge|raise a pr|open a pr)( it| this| that| them)?[\s.!]*$", F)
VERIFY_RX = re.compile(r"\b((re-?)?run|execute|try)\b.{0,40}\b(tests?|suite|specs?|pytest|jest|vitest|build|lint\w*|tsc|typecheck|checks?|e2e|the app|locally)\b|\b(take|grab) a screenshot\b|\bscreenshot (it|the)\b|\bin (the|a|my) browser\b|\bcheck (it|the page|the output|that it)\b|\btest (it|this|everything) (out|again|properly|end to end)\b|\btest (it|this|that|the (change|fix|endpoint|api))\b|\b(verify|confirm|prove|make sure|double[- ]check|check (that|if|whether|it|this))\b|\bshow me (the )?(output|result|diff|logs?|tests?)\b|\bdoes it (work|pass|build|compile)\b", F)
QWORD_RX = re.compile(r"^\s*(why|how|what|when|where|which|who|explain|can you explain|could you explain|walk me through|help me understand|is (it|this|that|there)|does (it|this|that)|are (we|you|they|these)|do (we|you|they)|should (we|i)|what'?s|whats)\b", F)
ASK_EDIT_RX = re.compile(r"^\s*(can|could|would|will) you (please )?(add|fix|change|update|implement|create|remove|delete|refactor|rename|move|write|make|run|try|use|do|build|set|put|deploy|push|commit)\b", F)
LOOK_INTO_RX = re.compile(r"^\s*(please )?(investigate|research|look into|find out|figure out|explore|compare|analy[sz]e|summari[sz]e|describe|tell me|walk me through|check (if|whether|why|how))\b", F)
SENTENCE_Q_RX = re.compile(r"\?(\s|$)")
CORRECT_RX = re.compile(r"\b(wrong|incorrect|not (right|correct|working|what i (asked|wanted|meant))|doesn'?t (work|compile|build|run|pass|load|show)|didn'?t (work|fix|help|change)|isn'?t (working|right|correct|fixed)|still (fail\w*|broken|not|wrong|the same|happening|there|showing|getting|seeing)|broke|broken|regress\w*|that'?s not|nope|revert|undo|you (missed|forgot|broke|removed|deleted|changed)|same (error|issue|problem)|it (fails|crashes|errors))\b|^\s*no\b[,.!]", F)
STEER_RX = re.compile(r"\b(instead|rather|actually|don'?t|do not|keep|only|just|also|change|rename|move|use|make (it|sure|the)|switch|remove|drop|add|put|let'?s|lets|split|separate|simplify|focus|skip|ignore|stop)\b", F)
NEWTASK_RX = re.compile(r"^\s*(now|next|new task|another (thing|task)|unrelated|separately|moving on|switching to|different (topic|task|question)|let'?s (now |move on|work on|switch))\b", F)
GENERIC_RETRY_RX = re.compile(r"^\s*(try again|again|still (failing|broken|not working|the same|same)|same (error|issue|thing)|didn'?t work|doesn'?t work|not working|fix (it|this)|it'?s broken|nope|no)[\s.!]*$", F)

PATH_RX = re.compile(r"(?<![\w.\\/-])[\w.\\/-]+\.(py|pyi|ts|tsx|js|jsx|mjs|go|rs|java|kt|rb|php|cs|cpp|cc|c|h|md|json|ya?ml|toml|sql|sh|ps1|css|scss|html|vue|svelte|tf|ini|cfg|env|lock|txt|ipynb|dart|swift)\b|(^|\s)\.{0,2}/?[\w.-]+/[\w.-]+/?[\w./-]*|`[^`\n]{2,80}`|\b\w+\(\)|\b(GET|POST|PUT|PATCH|DELETE) /\S+|(^|\s)@[\w./-]{3,}|\b[a-z][a-z0-9]+_[a-z0-9_]+\b|\b[a-z]+[A-Z][A-Za-z0-9]+\b|\b[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]+\b")
CONSTRAINT_RX = re.compile(r"\b(don'?t|do not|never|must( not)?|without|only|keep|avoid|instead of|no (new )?(deps|dependenc\w+|librar\w+|packages?)|not (use|change|touch|modify|break)|stay (within|under)|at most|at least|limit(ed)? to|max(imum)?|min(imum)?|version|backwards? compatib\w+|same (api|interface|behaviou?r)|in memory|no (redis|db|database|framework))\b", F)
DONE_RX = re.compile(r"\b(done when|should (return|show|output|print|be|have|pass|fail|work|look|display|render|respond|produce)|expected|expect(ing)?|so that|until|acceptance|must pass|(make|get) (the )?tests? (to )?pass|returns? (a |an )?\d{3}|e\.g\.|for example|for instance|like this|output should|result should|success (is|means|looks)|the goal is|i want (it|to see))\b", F)
MATERIAL_RX = re.compile(r"(#\d+\b|\bissue\b|\bPR\b|pull request|\bspec\b|design doc|\bplan\.md\b|\bthe plan\b|README|\bdocs?/|\w\.md\b|ticket|jira|linear|https?://|earlier (session|conversation)|last (time|session)|previous (session|conversation|pr)|as (discussed|agreed)|according to|per the|see (the )?(doc|file|spec))", F)
CITE_RX = re.compile(r"\b(you (said|wrote|changed|added|used|removed|deleted|made|put|called|named|set)|line \d+|that (function|change|diff|test|file|error|output|approach|query|method|class|fix)|this (error|output|warning|line|diff|change|fix)|the (error|output|diff|change|warning|fix) (you|above|here))\b", F)
HYPO_RX = re.compile(r"\b(because|probably|i think|i suspect|maybe|might be|could be|seems|looks like|the (issue|problem|cause|bug|culprit) (is|was|might|could|seems)|caused by|due to|root cause|repro(duce)?|add (some )?log(ging)?|print (out|the)|bisect|revert|roll ?back|narrow (it )?down|isolate|my guess|i bet|it'?s (because|the))\b", F)
CHALLENGE_RX = re.compile(r"(are you sure|really\?|prove it|show me|how do you know|did you (actually |really )?(run|test|check|verify)|is that (true|right|correct)|double[- ]check|you (claimed|said it (works|passes))|where('?s| is) the (evidence|proof|output)|that doesn'?t (look|seem) right)", F)
PLAN_RX = re.compile(r"(plan (it |this |that )?(first|before|out)|make a plan|write (up )?a plan|propose (a |an )?(plan|approach)|(don'?t|do not) (code|implement|write (any )?code|start coding|change anything|edit anything|make (any )?changes)( yet| until| before)|no code yet|before (you )?(code|implement|start|change)|outline (the|an|your) approach|design (it )?first|just (plan|investigate|explore|look into|research|read)|investigate first|think (it )?through first|what'?s your plan|give me (a|the) plan)", F)
TOKEN_RX = re.compile(r"`([^`\n]{2,60})`|\b([A-Za-z_][\w]*[._][\w.]+|[a-z]+[A-Z]\w+|[A-Z][a-z]+[A-Z]\w+|\w*\d\w*[A-Za-z]\w*|\w*[A-Za-z]\w*\d\w*)\b")


def _distinct_tokens(text: str) -> set[str]:
    out = set()
    for m in TOKEN_RX.finditer(text or ""):
        tok = (m.group(1) or m.group(2) or "").strip().lower()
        if len(tok) >= 4 and not tok.isdigit():
            out.add(tok)
    return out


PASTE_TAG_RX = re.compile(r"</?pasted_content\b[^>]*>")
THANKS_RX = re.compile(r"^\s*(thanks|thank you|thx|ty|cheers|nice|great|cool|awesome|perfect|good job|well done|wow|haha|lol|ok|okay|hmm+|hi|hello|hey)\b[\s.!,]*(thanks|thank you|a lot|so much|man|bro|buddy|mate|again)?[\s.!,]*$", F)


def own_words(text: str) -> str:
    typed = split_pastes(text)[0].replace("[pasted]", " ")
    keep = [ln for ln in typed.splitlines() if ln.strip() and not ERROR_RX.search(ln) and looks_like_log_or_code(ln) == 0]
    return " ".join(keep)


def asks(text: str) -> bool:
    """Whether a prompt asks to understand something, rather than for work to be done."""
    typed = split_pastes(text)[0]
    return bool(QWORD_RX.search(typed) or LOOK_INTO_RX.search(typed) or SENTENCE_Q_RX.search(typed)) and not ASK_EDIT_RX.search(typed)


def pattern_label(turn: dict, first_in_session: bool) -> dict:
    text = turn.get("text") or ""
    typed, pasted = split_pastes(text)
    text = PASTE_TAG_RX.sub(" ", text)
    low = typed.lower()
    checks = set()
    # context checks read pasted material too; intent checks and the type read only what the person typed
    if turn.get("sel") or turn.get("open_file") or turn.get("att_file") or PATH_RX.search(text):
        checks.add("names_target")
    if CONSTRAINT_RX.search(text):
        checks.add("states_constraint")
    if DONE_RX.search(text):
        checks.add("states_done")
    evidence = bool(ERROR_RX.search(text)) or turn.get("img", 0) > 0
    if evidence:
        checks.add("gives_evidence")
    if MATERIAL_RX.search(text) or (len(pasted) >= 200 and looks_like_log_or_code(pasted) < 0.3):
        checks.add("points_to_material")
    if CITE_RX.search(typed) or (_distinct_tokens(typed) & _distinct_tokens(turn.get("prev_agent") or "")):
        if turn.get("prev_agent"):
            checks.add("cites_specific_output")
    if HYPO_RX.search(typed):
        checks.add("adds_hypothesis")
    if CHALLENGE_RX.search(typed):
        checks.add("challenges_claim")
    if PLAN_RX.search(typed) or turn.get("plan_mode"):
        checks.add("asks_plan")
    if VERIFY_RX.search(typed):
        checks.add("requests_check")
    words = own_words(text)
    short = typed.strip()
    if first_in_session or (NEWTASK_RX.search(typed) and not CORRECT_RX.search(typed)):
        typ = "new_task"
    elif turn.get("via") == "reject_reason":
        typ = "correct" if CORRECT_RX.search(typed) else "steer"
    elif turn.get("via") == "answer":
        typ = "steer"
    elif evidence and turn.get("img", 0) == 0 and len(words) < 150 and looks_like_log_or_code(pasted or text) >= 0.3:
        typ = "error_paste"
    elif len(short) <= 80 and (APPROVE_RX.match(short) or SHIP_RX.match(short)):
        typ = "approve"
    elif CORRECT_RX.search(typed):
        typ = "correct"
    elif VERIFY_RX.search(typed) and len(typed) < 300:
        typ = "verify_request"
    elif (QWORD_RX.search(typed) or low.rstrip().endswith("?")) and not ASK_EDIT_RX.search(typed):
        typ = "understand"
    elif THANKS_RX.match(short):
        typ = "other"
    elif STEER_RX.search(typed) or len(words.split()) >= 3 or pasted:
        typ = "steer"
    else:
        typ = "other"
    return {"type": typ, "checks": sorted(checks), "quote": "", "src": "pattern"}


def pattern_labels(sessions: list[dict]) -> dict:
    out = {}
    for s in sessions:
        first = True
        for ev in s["events"]:
            if ev.get("k") != "human":
                continue
            out[ev["id"]] = pattern_label(ev, first)
            first = False
    return out


def select_for_model(sessions: list[dict], max_turns: int) -> list[str]:
    def has_edits(s):
        return any(is_edit(ev) for ev in s["events"])
    ordered = sorted(sessions, key=lambda s: (not has_edits(s), -(s.get("end") or 0)))
    chosen = []
    for s in ordered:
        ids = [ev["id"] for ev in s["events"] if ev.get("k") == "human"]
        if not ids:
            continue
        if len(chosen) + len(ids) > max_turns and chosen:
            continue
        chosen.extend(ids[: max_turns - len(chosen)])
        if len(chosen) >= max_turns:
            break
    return chosen


def write_batches(sessions: list[dict], ids: list[str], out_dir: str, batch_size: int) -> list[str]:
    want = set(ids)
    rows = []
    for s in sessions:
        humans = [ev for ev in s["events"] if ev.get("k") == "human"]
        files: list[str] = []
        for ev in s["events"]:
            if is_edit(ev):
                for f in ev.get("files") or [ev.get("file")]:
                    b = os.path.basename(f or "")
                    if b and b not in files:
                        files.append(b)
            if ev.get("k") == "human" and ev["id"] in want:
                flags = [n for n, on in (("ide_selection", ev.get("sel")), ("opened_file", ev.get("open_file")),
                                         ("attached_file", ev.get("att_file")), ("plan_mode", ev.get("plan_mode"))) if on]
                if ev.get("img"):
                    flags.append(f"images:{ev['img']}")
                rows.append({"id": ev["id"], "project": os.path.basename((s.get("cwd") or "").rstrip("\\/")) or "?",
                             "position": f"turn {humans.index(ev) + 1} of {len(humans)} in this session",
                             "via": ev.get("via"), "flags": flags, "files_edited_so_far": files[-8:],
                             "agent_before": ev.get("prev_agent") or "", "turn": clip_middle(compact_pastes(ev.get("text") or ""), 1400, 300)})
    os.makedirs(out_dir, exist_ok=True)
    for old in glob.glob(os.path.join(out_dir, "batch_*.json")):
        os.remove(old)
    paths = []
    for i in range(0, len(rows), batch_size):
        name = f"batch_{i // batch_size + 1:03d}"
        p = os.path.join(out_dir, name + ".json")
        write_json(p, {"batch": name, "prompt_version": PROMPT_VERSION, "turns": rows[i:i + batch_size]})
        paths.append(p)
    return paths


def load_model_labels(out_dir: str) -> tuple[dict, list[str]]:
    labels, problems = {}, []
    for p in sorted(glob.glob(os.path.join(out_dir, "batch_*.json"))):
        try:
            data = read_json(p)
        except (OSError, ValueError) as exc:
            problems.append(f"{os.path.basename(p)}: unreadable ({exc.__class__.__name__})")
            continue
        items = data.get("labels") if isinstance(data, dict) else None
        if not isinstance(items, dict):
            problems.append(f"{os.path.basename(p)}: no 'labels' object")
            continue
        for tid, lab in items.items():
            if not isinstance(lab, dict) or lab.get("type") not in TURN_TYPES:
                problems.append(f"{os.path.basename(p)}: {tid} has no valid type")
                continue
            checks = [c for c in lab.get("checks") or [] if c in CHECKS]
            bad = [c for c in lab.get("checks") or [] if c not in CHECKS]
            if bad:
                problems.append(f"{os.path.basename(p)}: {tid} unknown checks {bad}")
            labels[tid] = {"type": lab["type"], "checks": sorted(set(checks)), "quote": scrub(str(lab.get("quote") or ""))[:160],
                           "src": "model"}
    return labels, problems


def batch_status(batch_dir: str, out_dir: str) -> dict:
    batches = sorted(os.path.basename(p) for p in glob.glob(os.path.join(batch_dir, "batch_*.json")))
    done = set(os.path.basename(p) for p in glob.glob(os.path.join(out_dir, "batch_*.json")))
    missing_turns = []
    for b in batches:
        if b not in done:
            continue
        want = {t["id"] for t in read_json(os.path.join(batch_dir, b)).get("turns", [])}
        try:
            got = set((read_json(os.path.join(out_dir, b)).get("labels") or {}).keys())
        except (OSError, ValueError):
            got = set()
        missing_turns.extend(sorted(want - got))
    return {"batches": batches, "labelled": sorted(done & set(batches)), "missing": [b for b in batches if b not in done],
            "turns_missing_in_labelled_batches": missing_turns}
