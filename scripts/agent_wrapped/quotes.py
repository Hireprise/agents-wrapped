"""Prompts for the quote card: picked on this machine, and only the picked ones are sent.

Candidates are short prompts that read funny, frustrated, wholesome or sent in the small hours. People run this on work
laptops, so a prompt is offered only when every word in it is on a list of ordinary words, in capitals or not: names of
clients, projects and people aren't on it, unless one is itself such a word. Links, emails, paths, code, amounts and
numbers of three digits or more, however they are spaced, are dropped too. A pick may cut words from a quote but never add
any, so a quote on a card is always something they really typed.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime

from .allowlists import own_text
from .plain_words import all_plain
from .stats import is_shout, prompts_of
from .store import out_dir

KINDS = ("funniest", "frustrated", "wholesome", "late_night")
MAX_QUOTES = 3
MAX_CHARS = 80
MIN_CHARS = 4
REDACTION = "…"

_URL_RX = re.compile(r"https?://|www\.|\b[a-z0-9-]+\.(com|io|dev|ai|net|org|app|co|in|xyz)\b", re.I)
_EMAIL_RX = re.compile(r"@")
_PATH_RX = re.compile(r"[\\/][\w.-]+[\\/]|[A-Za-z]:\\|~/|\./|\.\./|\w+\.(py|ts|tsx|js|jsx|json|md|yml|yaml|toml|sh|go|rs|java|rb|php|css|html|sql|env|txt)\b", re.I)
_CODE_RX = re.compile(r"`|[{};<>]|=>|==|\(\)|\w+\(\w*|\w+_\w+|\w+\.\w+\(")
_SECRET_RX = re.compile(r"[A-Za-z0-9+/=_-]{20,}|\b[0-9a-f]{12,}\b|\d(\D*\d){2}|\d\s*%|\d[.,:]\d|[$€£¥₹]", re.I)
_CAPITALISED_RX = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]{2,}\b")

_FRUSTRATED = re.compile(r"\b(why|still|again|wtf|seriously|broken|broke|stop|ugh|nope|omg|come on|what the|for real|are you kidding|i said|i told you|not working|doesn'?t work)\b", re.I)
_WHOLESOME = re.compile(r"\b(please|thank you|thanks|love|amazing|awesome|perfect|beautiful|great job|good job|well done|you'?re the best|legend|hero|nice work|brilliant)\b", re.I)
_FUNNY = re.compile(r"\b(lol|lmao|haha+|hehe|bro|dude|buddy|my friend|literally|i swear|pls|plz|just do it|for the love of|my guy|bestie|chief|boss)\b|[😂🤣💀😭🙏🔥]", re.I)


def clean(text: str | None) -> str | None:
    """The prompt as a card may show it, or None when it is too long, too short or could hold something private."""
    t = " ".join(own_text(text).split())
    if not (MIN_CHARS <= len(t) <= MAX_CHARS) or len(t.split()) < 2 or t.startswith("/"):
        return None
    # The server refuses characters that don't print, such as the joiner inside some emoji.
    if not t.isprintable() or any(rx.search(t) for rx in (_URL_RX, _EMAIL_RX, _PATH_RX, _CODE_RX, _SECRET_RX)):
        return None
    # A capitalised word mid-sentence is often a name, a client or a product, even when it is a plain word too.
    if (_CAPITALISED_RX.search(t) and not is_shout(t)) or not all_plain(t):
        return None
    return t


def _score(text: str, hour: int) -> tuple[str, int]:
    marks = {
        "frustrated": len(_FRUSTRATED.findall(text)) + (3 if is_shout(text) else 0) + text.count("!!") + text.count("?!"),
        "wholesome": len(_WHOLESOME.findall(text)),
        "funniest": len(_FUNNY.findall(text)) + (1 if text.endswith("?") and len(text.split()) <= 6 else 0),
        "late_night": 2 if hour < 5 else 0,
    }
    kind = max(KINDS, key=lambda k: (marks[k], -KINDS.index(k)))
    return kind, sum(marks.values())


def candidates(sessions: list[dict], limit: int = 12) -> list[dict]:
    """Prompts worth a look, best first, each with a guessed kind; kept on this machine."""
    seen, out = set(), []
    for s in sessions:
        for ev in prompts_of(s):
            if ev.get("via") not in ("prompt", "queued") or not ev.get("t"):
                continue
            text = clean(ev.get("text"))
            if not text or text.lower() in seen:
                continue
            when = datetime.fromtimestamp(ev["t"])
            kind, score = _score(text, when.hour)
            if score < 2:
                continue
            seen.add(text.lower())
            out.append({"kind": kind, "text": text, "hour": when.hour, "date": when.date().isoformat(), "score": score})
    out.sort(key=lambda c: (-c["score"], len(c["text"])))
    return [{"id": i, **{k: v for k, v in c.items() if k != "score"}} for i, c in enumerate(out[:limit], 1)]


def is_cut_of(edited: str, original: str) -> bool:
    """True when every word of the edit appears in the original, in order: words may be cut, never added."""
    words = iter(w.lower() for w in original.split())
    wanted = [w.lower() for w in edited.replace(REDACTION, " ").split()]
    return bool(wanted) and all(any(w == o for o in words) for w in wanted)


def valid(q: dict) -> bool:
    return (isinstance(q, dict) and set(q) == {"kind", "text", "hour"} and q["kind"] in KINDS
            and clean(q["text"]) == q["text"]
            and (q["hour"] is None or (isinstance(q["hour"], int) and not isinstance(q["hour"], bool) and 0 <= q["hour"] <= 23)))


def _candidates_path() -> str:
    return os.path.join(out_dir(), "quote_candidates.json")


def _approved_path() -> str:
    return os.path.join(out_dir(), "quotes.json")


def save_candidates(found: list[dict]) -> str:
    p = _candidates_path()
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(found, fh, ensure_ascii=False, indent=1)
    return p


def load_candidates() -> list[dict]:
    try:
        with open(_candidates_path(), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return []
    return got if isinstance(got, list) else []


def load_approved() -> list[dict]:
    """The quotes picked for the page, checked again so a hand-edited file can't add anything."""
    try:
        with open(_approved_path(), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return []
    return [q for q in got if valid(q)][:MAX_QUOTES] if isinstance(got, list) else []


def save_approved(chosen: list[dict]) -> None:
    with open(_approved_path(), "w", encoding="utf-8") as fh:
        json.dump(chosen[:MAX_QUOTES], fh, ensure_ascii=False, indent=1)


def approve(picks: list[dict]) -> tuple[list[dict], list[str]]:
    """picks: [{id, kind?, text?}] from the last candidates. Returns the picked quotes and any problems."""
    by_id = {c["id"]: c for c in load_candidates()}
    chosen, problems = [], []
    for pick in picks[:MAX_QUOTES]:
        c = by_id.get(pick.get("id")) if isinstance(pick, dict) else None
        if not c:
            problems.append(f"No candidate {pick.get('id') if isinstance(pick, dict) else pick}. Run quotes candidates first.")
            continue
        kind = pick.get("kind") or c["kind"]
        text = " ".join(str(pick.get("text") or c["text"]).split())
        if kind not in KINDS:
            problems.append(f"Candidate {c['id']}: kind must be one of {', '.join(KINDS)}.")
            continue
        if not is_cut_of(text, c["text"]):
            problems.append(f"Candidate {c['id']}: an edit may only cut words, never add or change them.")
            continue
        if clean(text) != text:
            problems.append(f"Candidate {c['id']}: the edited text can't go on a card.")
            continue
        chosen.append({"kind": kind, "text": text, "hour": c.get("hour")})
    if len(picks) > MAX_QUOTES:
        problems.append(f"At most {MAX_QUOTES} quotes; the rest were left out.")
    return chosen, problems
