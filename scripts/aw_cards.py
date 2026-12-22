"""The seven 1080x1350 cards, the report page that shows them, and the deck page the carousel PDF prints from.

Card copy is chosen here from the numbers in aw_stats; every value printed on a card is escaped.
"""
from __future__ import annotations

import base64
import html
import math
import os
import re
from datetime import datetime

from aw_world import SOURCES, duration, times


ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
TOTAL = 7
FONTS = [("BDO Grotesk", 500, "BDOGrotesk-Medium.woff2"), ("BDO Grotesk", 600, "BDOGrotesk-DemiBold.woff2"),
         ("BDO Grotesk", 700, "BDOGrotesk-Bold.woff2"), ("Geist Mono", 400, "GeistMono-Regular.woff2"),
         ("Geist Mono", 500, "GeistMono-Medium.woff2")]

THEMES = {
    "orchestrator": {"bg": "#375cf5", "fg": "#ffffff", "label": "#e8f0ff", "deep": "#20368f", "accent": "#ffffff", "logo": "white"},
    "architect": {"bg": "#0c6b41", "fg": "#ffffff", "label": "#e7f7ef", "deep": "#08482c", "accent": "#ffffff", "logo": "white"},
    "pair_programmer": {"bg": "#8430d6", "fg": "#ffffff", "label": "#f5edfe", "deep": "#5a1f96", "accent": "#e3cdfc", "logo": "white"},
    "reviewer": {"bg": "#1c1d1f", "fg": "#ffffff", "label": "#aab2bf", "deep": "#2e3238", "accent": "#6883f8", "logo": "white"},
    "investigator": {"bg": "#c92f2f", "fg": "#ffffff", "label": "#fdecec", "deep": "#8f1f1f", "accent": "#ffffff", "logo": "white"},
    "delegator": {"bg": "#e8f0ff", "fg": "#1c1d1f", "label": "#2749d4", "deep": "#ffffff", "accent": "#375cf5", "logo": "dark"},
    "vibe_coder": {"bg": "#e0910a", "fg": "#1c1d1f", "label": "#1c1d1f", "deep": "#1c1d1f", "accent": "#1c1d1f", "logo": "dark"},
    "shapeshifter": {"bg": "#f5edfe", "fg": "#1c1d1f", "label": "#8430d6", "deep": "#ffffff", "accent": "#8430d6", "logo": "dark"},
}
TAGLINES = {
    "orchestrator": "You don't code with an agent. You run a team of them.",
    "architect": "Blueprint first, agents second. You plan it, then let it build.",
    "pair_programmer": "Two keyboards, one brain. You build it turn by turn, side by side.",
    "reviewer": "Nothing ships without your eyes on it.",
    "investigator": "You use AI to understand, not just to ship.",
    "delegator": "Clear ask, step back, ship.",
    "vibe_coder": "Vibes first, questions later. You set the direction and let the agent ride the wave.",
    "shapeshifter": "A different coder on every project. No box fits you.",
}

CSS = """
*{box-sizing:border-box}
.card{width:1080px;height:1350px;padding:72px;display:flex;flex-direction:column;gap:36px;overflow:hidden;
  font-family:'BDO Grotesk','Helvetica Neue',Arial,sans-serif;-webkit-font-smoothing:antialiased}
.card .top{display:flex;justify-content:space-between;align-items:center;font-family:'Geist Mono',monospace;font-size:22px;
  font-weight:500;letter-spacing:.09em;text-transform:uppercase}
.card .body{flex:1;min-height:0;display:flex;flex-direction:column;justify-content:center}
.card .foot{display:flex;justify-content:space-between;align-items:center}
.card .foot img{height:34px;width:auto;display:block}
.card .foot span{font-family:'Geist Mono',monospace;font-size:22px;font-weight:500}
.card .label{font-family:'Geist Mono',monospace;font-size:24px;font-weight:500;letter-spacing:.09em;text-transform:uppercase}
.card .mono{font-family:'Geist Mono',monospace}
.card h1{margin:0;font-weight:700;text-wrap:balance}
.card p{margin:0;text-wrap:pretty}
.card .sep{letter-spacing:0}
.card .pill{display:inline-flex;align-items:center;height:56px;padding:0 24px;border-radius:999px;font-family:'Geist Mono',monospace;
  font-size:22px;font-weight:500;letter-spacing:.06em;text-transform:uppercase;white-space:nowrap}
.card .stat{display:flex;flex-direction:column;gap:8px;min-width:0}
.card .stat .k{font-family:'Geist Mono',monospace;font-size:22px;letter-spacing:.09em;text-transform:uppercase}
.card .stat .v{font-weight:700;letter-spacing:-.02em;white-space:nowrap;line-height:1.1}
"""


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def _b64(path: str) -> str:
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")


def font_css() -> str:
    out = []
    for fam, weight, f in FONTS:
        p = os.path.join(ASSETS, "fonts", f)
        if os.path.isfile(p):
            out.append(f"@font-face{{font-family:'{fam}';src:url(data:font/woff2;base64,{_b64(p)}) format('woff2');"
                       f"font-weight:{weight};font-style:normal;font-display:block}}")
    return "\n".join(out)


_LOGOS: dict[str, str] = {}


def logo(kind: str) -> str:
    if kind not in _LOGOS:
        p = os.path.join(ASSETS, "logos", "lockup-white.svg" if kind == "white" else "lockup-dark.svg")
        _LOGOS[kind] = "data:image/svg+xml;base64," + _b64(p)
    return _LOGOS[kind]


# ---------- formatting ----------

def compact(n) -> str:
    n = float(n or 0)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= div:
            v = n / div
            s = f"{v:.0f}" if v >= 100 else f"{v:.1f}"
            return s.rstrip("0").rstrip(".") + suf if "." in s else s + suf
    return f"{int(n):,}"


def commas(n) -> str:
    return f"{int(n or 0):,}"


def num(text: str) -> str:
    """Escaped text whose commas keep normal tracking; at the display sizes' tight tracking a comma runs into the next digit."""
    return "".join('<span class="sep">,</span>' if c == "," else html.escape(c) for c in str(text))


def pct(x: float) -> str:
    v = 100 * (x or 0)
    if v >= 99 and v < 100:
        return f"{v:.1f}%"
    if 0 < v < 1:
        return "<1%"
    return f"{v:.0f}%"


def hour_label(h: int) -> str:
    return f"{12 if h % 12 == 0 else h % 12} {'AM' if h < 12 else 'PM'}"


def nice_date(d: str, year: bool = False) -> str:
    dt = datetime.strptime(d, "%Y-%m-%d")
    return f"{dt.day} {dt.strftime('%b')}" + (f" {dt.year}" if year else "")


def fit_size(text: str, width: int, maximum: int, ratio: float = 0.58) -> int:
    """A font size at which `text` fits `width`, assuming an average glyph of `ratio` em."""
    return max(28, min(maximum, int(width / (ratio * max(1, len(text))))))


def _rng(seed: int):
    state = seed or 1
    while True:
        state = (1103515245 * state + 12345) % 2147483648
        yield state / 2147483648


# ---------- illustrations (936 x 470 drawing space) ----------

def _svg(inner: str, height: int, label: str, width: int = 936) -> str:
    return (f'<svg width="{width}" height="{height}" viewBox="0 0 936 470" role="img" aria-label="{esc(label)}" '
            f'style="display:block;flex:none">{inner}</svg>')


def ill_orchestrator(th, h, w=936):
    pts = [(848, 235), (736.7, 362.3), (468, 415), (199.3, 362.3), (88, 235), (199.3, 107.7), (468, 55), (736.7, 107.7)]
    names = ["explore", "plan", "build", "test", "review", "browser", "research", "docs"]
    lines = "".join(f'<line x1="468" y1="235" x2="{x}" y2="{y}"/>' for x, y in pts)
    dots = "".join(f'<circle cx="{468 + (x - 468) * .55:.1f}" cy="{235 + (y - 235) * .55:.1f}" r="6"/>' for x, y in pts)
    boxes = "".join(f'<rect x="{x - 56}" y="{y - 32}" width="112" height="64" rx="16"/>' for x, y in pts)
    text = "".join(f'<text x="{x}" y="{y + 6}">{n}</text>' for (x, y), n in zip(pts, names))
    inner = (f'<g stroke="{th["fg"]}" stroke-opacity="0.5" stroke-width="2" stroke-dasharray="6 8">{lines}</g>'
             f'<g fill="{th["fg"]}">{dots}</g><g fill="{th["deep"]}" stroke="{th["fg"]}" stroke-width="2">{boxes}</g>'
             f'<g fill="{th["fg"]}" font-family="Geist Mono, monospace" font-size="18" text-anchor="middle">{text}</g>'
             f'<circle cx="468" cy="235" r="104" fill="none" stroke="{th["fg"]}" stroke-opacity="0.35" stroke-width="2"/>'
             f'<circle cx="468" cy="235" r="78" fill="{th["fg"]}"/>'
             f'<text x="468" y="245" fill="{th["bg"]}" font-family="Geist Mono, monospace" font-size="28" font-weight="500" '
             f'text-anchor="middle" letter-spacing="2">YOU</text>')
    return _svg(inner, h, "You at the centre, linked to eight agents", w)


def ill_architect(th, h, w=936):
    fg = th["fg"]
    grid = "".join(f'<line x1="{x}" y1="0" x2="{x}" y2="470"/>' for x in range(0, 937, 39))
    grid += "".join(f'<line x1="0" y1="{y}" x2="936" y2="{y}"/>' for y in range(10, 470, 39))
    walls = ('<rect x="180" y="80" width="576" height="320" rx="4"/>'
             '<path d="M420 80V250M420 310V400M420 240H600M660 240H756"/>')
    doors = '<path d="M420 250A60 60 0 0 1 480 310M600 240A60 60 0 0 1 660 180"/>'
    dims = ('<path d="M180 40H756M180 28V52M756 28V52M136 80V400M124 80H148M124 400H148"/>')
    labels = ('<g fill="{0}" font-family="Geist Mono, monospace" font-size="20" letter-spacing="2" text-anchor="middle">'
              '<text x="300" y="246">PLAN</text><text x="588" y="166">BUILD</text><text x="588" y="326">SHIP</text></g>').format(fg)
    tag = (f'<rect x="388" y="24" width="160" height="32" fill="{th["bg"]}"/>'
           f'<text x="468" y="47" fill="{fg}" font-family="Geist Mono, monospace" font-size="18" letter-spacing="2" text-anchor="middle">SPEC</text>')
    inner = (f'<g stroke="{fg}" stroke-opacity="0.14" stroke-width="1">{grid}</g>'
             f'<g fill="none" stroke="{fg}" stroke-width="6" stroke-linejoin="round">{walls}</g>'
             f'<g fill="none" stroke="{fg}" stroke-width="2" stroke-dasharray="5 6">{doors}</g>'
             f'<g fill="none" stroke="{fg}" stroke-width="2">{dims}</g>{tag}{labels}')
    return _svg(inner, h, "A floor plan drawn on a blueprint grid", w)


def ill_pair(th, h, w=936):
    def wave(sign):
        return " ".join(f"{x},{235 + sign * 120 * math.sin(2 * math.pi * x / 312):.1f}" for x in range(0, 937, 6))
    rungs = "".join(f'<line x1="{x}" y1="{235 - 120 * math.sin(2 * math.pi * x / 312):.1f}" x2="{x}" '
                    f'y2="{235 + 120 * math.sin(2 * math.pi * x / 312):.1f}"/>' for x in range(26, 920, 39))
    inner = (f'<g stroke="{th["fg"]}" stroke-opacity="0.35" stroke-width="3">{rungs}</g>'
             f'<polyline points="{wave(1)}" fill="none" stroke="{th["fg"]}" stroke-width="12" stroke-linecap="round"/>'
             f'<polyline points="{wave(-1)}" fill="none" stroke="{th["accent"]}" stroke-width="12" stroke-linecap="round"/>'
             f'<rect x="900" y="{235 + 120 * math.sin(2 * math.pi * 900 / 312) - 30:.1f}" width="14" height="60" rx="3" fill="{th["fg"]}"/>'
             f'<rect x="900" y="{235 - 120 * math.sin(2 * math.pi * 900 / 312) - 30:.1f}" width="14" height="60" rx="3" fill="{th["accent"]}"/>')
    return _svg(inner, h, "Two strands woven together, one cursor on each", w)


def ill_reviewer(th, h, w=936):
    widths = [520, 380, 600, 300, 460, 560, 340, 500, 420]
    rows, marks = [], []
    for i, wd in enumerate(widths):
        y = 24 + i * 50
        rows.append(f'<rect x="40" y="{y}" width="{wd}" height="22" rx="11"/>')
        cx, cy = 720, y + 11
        if i == 5:
            marks.append(f'<circle cx="{cx}" cy="{cy}" r="19" fill="#c92f2f"/><path d="M{cx - 7} {cy - 7}L{cx + 7} {cy + 7}M{cx + 7} {cy - 7}L{cx - 7} {cy + 7}" stroke="#ffffff" stroke-width="4" stroke-linecap="round"/>')
        else:
            marks.append(f'<circle cx="{cx}" cy="{cy}" r="19" fill="{th["accent"]}"/><path d="M{cx - 8} {cy}l6 6l11 -12" fill="none" stroke="#ffffff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>')
    inner = (f'<g fill="{th["fg"]}" fill-opacity="0.3">{"".join(rows)}</g>{"".join(marks)}'
             f'<circle cx="430" cy="300" r="112" fill="none" stroke="{th["fg"]}" stroke-width="12"/>'
             f'<path d="M512 382L600 458" stroke="{th["fg"]}" stroke-width="24" stroke-linecap="round"/>')
    return _svg(inner, h, "Lines of code, each checked, under a magnifying glass", w)


def ill_investigator(th, h, w=936):
    fg = th["fg"]
    rings = "".join(f'<circle cx="468" cy="235" r="{r}"/>' for r in (100, 160, 220, 280))
    a0, a1 = math.radians(-60), math.radians(-20)
    sweep = (f'<path d="M468 235L{468 + 280 * math.cos(a0):.1f} {235 + 280 * math.sin(a0):.1f}'
             f'A280 280 0 0 1 {468 + 280 * math.cos(a1):.1f} {235 + 280 * math.sin(a1):.1f}Z" fill="{fg}" fill-opacity="0.16"/>')
    dots = "".join(f'<circle cx="{468 + r * math.cos(math.radians(a)):.1f}" cy="{235 + r * math.sin(math.radians(a)):.1f}" r="{s}"/>'
                   for r, a, s in ((220, -40, 10), (160, 140, 8), (280, 200, 7), (100, 60, 7), (250, 20, 9), (190, -120, 6)))
    inner = (f'<g fill="none" stroke="{fg}" stroke-opacity="0.35" stroke-width="2">{rings}</g>{sweep}'
             f'<line x1="468" y1="235" x2="{468 + 280 * math.cos(a1):.1f}" y2="{235 + 280 * math.sin(a1):.1f}" stroke="{fg}" stroke-width="3"/>'
             f'<g fill="{fg}">{dots}</g><circle cx="468" cy="235" r="70" fill="{fg}"/>'
             f'<text x="468" y="270" fill="{th["bg"]}" font-family="BDO Grotesk, Arial, sans-serif" font-size="104" font-weight="700" text-anchor="middle">?</text>')
    return _svg(inner, h, "A radar sweeping out from a question mark", w)


def ill_delegator(th, h, w=936):
    fg, ac = th["fg"], th["accent"]
    cards, arrows = [], []
    for i, y in enumerate((40, 190, 340)):
        cards.append(f'<rect x="620" y="{y}" width="260" height="96" rx="20" fill="#ffffff" stroke="{fg}" stroke-width="3"/>'
                     f'<rect x="650" y="{y + 28}" width="130" height="14" rx="7" fill="{fg}" fill-opacity="0.25"/>'
                     f'<rect x="650" y="{y + 56}" width="90" height="14" rx="7" fill="{fg}" fill-opacity="0.25"/>'
                     f'<circle cx="836" cy="{y + 48}" r="20" fill="{ac}"/>'
                     f'<path d="M827 {y + 48}l6 6l12 -13" fill="none" stroke="#ffffff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>')
        arrows.append(f'<path d="M232 235C420 235 440 {y + 48} 604 {y + 48}" marker-end="url(#dg-arrow)"/>')
    inner = (f'<defs><marker id="dg-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto">'
             f'<path d="M0 0L10 5L0 10z" fill="{ac}"/></marker></defs>'
             f'<g fill="none" stroke="{ac}" stroke-width="4" stroke-dasharray="10 10">{"".join(arrows)}</g>{"".join(cards)}'
             f'<circle cx="150" cy="235" r="82" fill="{fg}"/>'
             f'<text x="150" y="245" fill="#ffffff" font-family="Geist Mono, monospace" font-size="28" font-weight="500" text-anchor="middle" letter-spacing="2">YOU</text>')
    return _svg(inner, h, "You handing three tasks off, each one checked", w)


def ill_vibe(th, h, w=936):
    fg = th["fg"]
    paths = "".join(
        f'<path d="M0,{y} C78,{y - a} 156,{y - a} 234,{y} S390,{y + a} 468,{y} S624,{y - a} 702,{y} S858,{y + a} 936,{y}" stroke-width="{sw}"/>'
        for y, a, sw in ((110, 50, 10), (170, 44, 8), (230, 38, 6), (290, 32, 5), (350, 26, 4), (410, 20, 3)))
    inner = (f'<g fill="none" stroke="{fg}" stroke-linecap="round">{paths}</g>'
             f'<circle cx="117" cy="46" r="22" fill="{fg}"/><circle cx="117" cy="46" r="8" fill="{th["bg"]}"/>')
    return _svg(inner, h, "Stacked waves with a dot riding the top crest", w)


def ill_shapeshifter(th, h, w=936):
    fg, ac = th["fg"], th["accent"]
    xs = [100, 284, 468, 652, 836]
    hexagon = " ".join(f"{836 + 70 * math.cos(math.radians(60 * k - 30)):.1f},{235 + 70 * math.sin(math.radians(60 * k - 30)):.1f}" for k in range(6))
    shapes = [f'<circle cx="100" cy="235" r="70" fill="{ac}"/>',
              f'<rect x="219" y="170" width="130" height="130" rx="40" fill="none" stroke="{fg}" stroke-width="8"/>',
              f'<rect x="403" y="170" width="130" height="130" rx="10" fill="{ac}" transform="rotate(20 468 235)"/>',
              f'<polygon points="652,160 727,295 577,295" fill="none" stroke="{fg}" stroke-width="8" stroke-linejoin="round"/>',
              f'<polygon points="{hexagon}" fill="{ac}"/>']
    arrows = "".join(f'<path d="M{a + 92} 235H{b - 92}" />' for a, b in zip(xs, xs[1:]))
    inner = (f'<line x1="0" y1="400" x2="936" y2="400" stroke="{fg}" stroke-opacity="0.2" stroke-width="2"/>'
             f'<g stroke="{fg}" stroke-width="3" stroke-dasharray="4 7">{arrows}</g>{"".join(shapes)}')
    return _svg(inner, h, "A circle turning into a square, a triangle and a hexagon", w)


ILLUSTRATIONS = {"orchestrator": ill_orchestrator, "architect": ill_architect, "pair_programmer": ill_pair,
                 "reviewer": ill_reviewer, "investigator": ill_investigator, "delegator": ill_delegator,
                 "vibe_coder": ill_vibe, "shapeshifter": ill_shapeshifter}


# ---------- cards ----------

def frame(n: int, year: str, bg: str, fg: str, muted: str, logo_kind: str, body: str, gap: int = 32,
          sample: bool = False) -> str:
    # a demo deck is marked top and bottom, so a crop that keeps either edge still says the numbers are made up
    tag = (f'<span style="display:inline-flex;align-items:center;gap:18px"><span style="border:2px solid currentColor;'
           f'border-radius:999px;padding:4px 14px">Sample</span>{n:02d} / {TOTAL:02d}</span>' if sample
           else f'<span>{n:02d} / {TOTAL:02d}</span>')
    foot = "Made-up numbers · wrapped.hireprise.com" if sample else "Get yours → wrapped.hireprise.com"
    return (f'<div class="card" style="background:{bg};color:{fg}">'
            f'<div class="top" style="color:{muted}"><span>Agent Wrapped ’{esc(year)}</span>{tag}</div>'
            f'<div class="body" style="gap:{gap}px">{body}</div>'
            f'<div class="foot"><img src="{logo(logo_kind)}" alt="HirePrise"><span>{foot}</span></div></div>')


def evidence(st: dict) -> str | None:
    k, f, m = st["type"]["key"], st["fun"], st["type"]["measures"]
    per_prompt = st["lines"]["added"] / max(1, st["prompts"])
    if k == "orchestrator":
        return f"{commas(f['subagents'])} subagents" if f["subagents"] else f"{commas(f['workflows'])} workflows run"
    if k == "architect":
        return f"{commas(f['plans'])} plans first" if f["plans"] else f"{m.get('T') or 1:g} turns a task"
    if k == "reviewer":
        return f"{commas(f['checks'])} checks run"
    if k == "investigator":
        return f"{commas(f['questions'])} questions asked"
    if k == "pair_programmer":
        return f"{m.get('T') or 0:g} turns a task"
    if k in ("delegator", "vibe_coder"):
        return f"{per_prompt:,.0f} lines a prompt"
    return f"{commas(st['projects'])} projects"


def card_type(st: dict, year: str) -> str:
    t = st["type"]
    th = THEMES[t["key"]]
    long = len(t["name"]) > 12
    pills = []
    ev = evidence(st)
    if ev:
        pills.append(f'<span class="pill" style="background:{th["fg"]};color:{th["bg"]}">{esc(ev)}</span>')
    near = t.get("near_name")
    # the near-tie line takes a badge's place, so the card carries no more than before
    for b in st["badges"][:1 if near else 2]:
        pills.append(f'<span class="pill" style="border:2px solid {th["fg"]}">{esc(b)}</span>')
    near_line = (f'<div style="font-size:38px;font-weight:600;line-height:1.1;color:{th["label"]};margin-top:14px">'
                 f'A hair from The {esc(near)}.</div>' if near else "")
    body = (f'<div class="label" style="color:{th["label"]}">Your type</div>'
            f'{ILLUSTRATIONS[t["key"]](th, 330 if long else 450)}'
            f'<div style="display:flex;flex-direction:column;gap:4px"><div style="font-size:56px;font-weight:600;line-height:1.1">The</div>'
            f'<h1 style="font-size:{116 if long else 128}px;line-height:.95;letter-spacing:-.035em">{esc(t["name"])}</h1>{near_line}</div>'
            f'<p style="font-size:40px;font-weight:500;line-height:1.25;max-width:900px">{esc(TAGLINES[t["key"]])}</p>'
            f'<div style="display:flex;gap:16px;flex-wrap:wrap">{"".join(pills)}</div>')
    return frame(1, year, th["bg"], th["fg"], th["fg"], th["logo"], body, gap=34, sample=bool(st.get("sample")))


def card_model(st: dict, year: str) -> str:
    models = st["models"]
    by_agent = not models
    if by_agent:
        # none of the agents used logs a model name (Antigravity doesn't), so the card splits by agent instead
        models = [{"name": a["name"], "replies": a["prompts"], "share": a["share"]} for a in st["agents"]]
    top = models[0]
    share = top["share"]
    quip = "Ride or die." if share >= 0.9 else ("A clear favourite." if share >= 0.6 else "You like to mix it up.")
    c1 = round(200 * share)
    c2 = round(200 * models[1]["share"]) if len(models) > 1 else 0
    c2 = max(c2, 1) if len(models) > 1 and c1 < 200 else c2
    cells = "".join(f'<div style="height:34px;border-radius:6px;background:{"#b886f7" if i < c1 else ("#6883f8" if i < c1 + c2 else "#4e5768")}"></div>'
                    for i in range(200))
    legend = [f'<span style="display:inline-flex;align-items:center;gap:12px"><span style="width:18px;height:18px;border-radius:4px;background:#b886f7"></span>'
              f'{esc(top["name"])} · {commas(top["replies"])} {"prompts" if by_agent else "replies"}</span>']
    if len(models) > 1:
        rest = models[1:]
        name = rest[0]["name"] if len(rest) == 1 else f'{rest[0]["name"]} + {len(rest) - 1} more'
        legend.append(f'<span style="display:inline-flex;align-items:center;gap:12px"><span style="width:18px;height:18px;border-radius:4px;background:#6883f8"></span>'
                      f'{esc(name)} · {commas(sum(m["replies"] for m in rest))}</span>')
    agent = st["agents"][0]
    agent_v = esc(agent["name"]) + (f' <span style="font-size:32px;font-weight:500;color:#aab2bf;letter-spacing:0">{pct(agent["share"])}</span>'
                                    if len(st["agents"]) > 1 else "")
    if st["surfaces"]:
        s0 = st["surfaces"][0]
        tot = sum(s["sessions"] for s in st["surfaces"])
        where_k, where_v = "Where", (f'{esc(s0["name"])} <span style="font-size:32px;font-weight:500;color:#aab2bf;letter-spacing:0">'
                                     f'{commas(s0["sessions"])} of {commas(tot)}</span>')
    else:
        where_k, where_v = "Sessions", commas(st["sessions"])
    size = fit_size(top["name"], 936, 180, 0.56)
    said = (f'took <span style="color:#b886f7">{pct(share)}</span> of your prompts. {quip}' if by_agent else
            f'wrote <span style="color:#b886f7">{pct(share)}</span> of your agent\'s replies. {quip}')
    body = (f'<div class="label" style="color:#b886f7">{"Your agent" if by_agent else "Your model"}</div>'
            f'<h1 style="font-size:{size}px;line-height:.92;letter-spacing:-.045em">{num(top["name"])}</h1>'
            f'<p style="font-size:44px;font-weight:500;line-height:1.22;max-width:920px">{said}</p>'
            f'<div style="display:grid;grid-template-columns:repeat(20,minmax(0,1fr));gap:8px;width:832px" role="img" '
            f'aria-label="200 squares split by model">{cells}</div>'
            f'<div class="mono" style="display:flex;gap:32px;flex-wrap:wrap;font-size:22px;color:#aab2bf">{"".join(legend)}</div>'
            f'<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:32px;border-top:2px solid #2e3238;padding-top:28px">'
            f'<div class="stat"><span class="k" style="color:#aab2bf">{"Agents used" if by_agent else "Your agent"}</span>'
            f'<span class="v" style="font-size:52px">{commas(len(st["agents"])) if by_agent else agent_v}</span></div>'
            f'<div class="stat"><span class="k" style="color:#aab2bf">{where_k}</span><span class="v" style="font-size:52px">{where_v}</span></div></div>')
    return frame(2, year, "#000000", "#ffffff", "#aab2bf", "white", body, gap=28, sample=bool(st.get("sample")))


WAR_AND_PEACE, GATSBY, PAGE = 780_000, 62_000, 400


def comparison(out: int) -> tuple[float, str]:
    if out >= WAR_AND_PEACE:
        n = out / WAR_AND_PEACE
        return n, f"That's {n:,.0f} copies of War and Peace." if n >= 2 else f"That's {n:.1f} copies of War and Peace."
    if out >= GATSBY:
        n = out / GATSBY
        return n, f"That's {n:,.0f} copies of The Great Gatsby." if n >= 2 else f"That's {n:.1f} copies of The Great Gatsby."
    pages = max(1, round(out / PAGE))
    return pages / 20, f"That's {pages:,} pages of a novel."


def shelf(n: float) -> str:
    books = max(1, min(54, round(n)))
    rnd = _rng(books * 7919)
    palette = ["#ffffff", "#e8f0ff", "#ffffff", "#f5edfe", "#b886f7"]
    widths = [0.85 + 0.2 * next(rnd) for _ in range(books)]
    room = 882 - 2 * (books - 1)
    # a full shelf runs edge to edge; a short one keeps books at their natural width
    scale = room / sum(widths) if 40.0 * sum(widths) > room else 40.0
    x, out = 0.0, []
    for w in widths:
        w *= scale
        hgt = 150 + 50 * next(rnd)
        out.append(f'<rect x="{x:.1f}" y="{210 - hgt:.1f}" width="{w:.1f}" height="{hgt:.1f}" rx="2" fill="{palette[int(next(rnd) * 5)]}"/>')
        x += w + 2
    return (f'<svg width="882" height="210" viewBox="0 0 882 210" role="img" aria-label="A shelf of {books} books" '
            f'style="display:block">{"".join(out)}</svg>')


def source_tag(key: str | None, color: str, est: bool = False) -> str:
    if not key:
        return ""
    return (f'<span class="mono" style="font-size:18px;letter-spacing:.04em;color:{color}">'
            f'{"Estimated · " if est else ""}Source: {esc(SOURCES[key][0])}</span>')


def world_row(text: str, key: str | None, line: str, muted: str, size: int = 36) -> str:
    """One comparison with the world: a sentence (HTML, numbers already escaped) and its source."""
    return (f'<div style="display:flex;flex-direction:column;gap:10px;border-top:2px solid {line};padding-top:22px">'
            f'<p style="font-size:{size}px;font-weight:600;line-height:1.2;letter-spacing:-.01em">{text}</p>{source_tag(key, muted)}</div>')


def rank_badge(top: int, what: str, key: str, bg: str = "#ffffff", fg: str = "#1c1d1f", muted: str = "#646e7e") -> str:
    return (f'<div style="display:flex;align-items:center;gap:32px;background:{bg};color:{fg};border-radius:28px;padding:26px 34px">'
            f'<span style="font-size:96px;font-weight:700;letter-spacing:-.045em;line-height:.9;white-space:nowrap">Top {top}%</span>'
            f'<span style="display:flex;flex-direction:column;gap:8px;min-width:0"><span style="font-size:32px;font-weight:600;line-height:1.15">{esc(what)}</span>'
            f'{source_tag(key, muted, est=True)}</span></div>')


def hl(text: str, color: str) -> str:
    return f'<span style="color:{color}">{text}</span>'


def card_tokens(st: dict, year: str) -> str:
    """The number, the daily average and one human-sized comparison; nothing else."""
    w = st.get("world") or {}
    out = int(st["tokens"].get("output", 0))
    if not out:
        return card_prompts(st, year)
    per_day = (st.get("pace") or {}).get("tokens_per_active_day") or out / max(1, st["window"]["active_days"])
    typing = w.get("typing")
    if typing and typing["hours"] >= 40:
        span = typing["span"][0].upper() + typing["span"][1:]
        wow = (f'<div style="display:flex;flex-direction:column;gap:14px;border-top:2px solid #b886f7;padding-top:32px">'
               f'<span style="font-size:{fit_size(span, 936, 110, 0.56)}px;font-weight:700;line-height:.95;letter-spacing:-.04em;color:#e3cdfc">{esc(span)}</span>'
               f'<span style="font-size:36px;font-weight:500;line-height:1.25">of full-time typing, for a person at 52 words a minute.</span>'
               f'{source_tag("typing", "#e3cdfc")}</div>')
    else:
        wow = (f'<p style="font-size:40px;font-weight:600;line-height:1.2;border-top:2px solid #b886f7;padding-top:32px">'
               f'{esc(comparison(out)[1])}</p>')
    body = (f'<div class="label" style="color:#f5edfe">Tokens</div>'
            f'<div style="display:flex;flex-direction:column;gap:14px"><h1 style="font-size:280px;line-height:.88;letter-spacing:-.06em">{num(compact(out))}</h1>'
            f'<p style="font-size:42px;font-weight:500;line-height:1.22">tokens your agents wrote since {esc(nice_date(st["window"]["from"]))}. '
            f'<span style="white-space:nowrap">About {esc(compact(per_day))} a day.</span></p></div>{wow}')
    return frame(3, year, "#8430d6", "#ffffff", "#ffffff", "white", body, gap=48, sample=bool(st.get("sample")))


def card_prompts(st: dict, year: str) -> str:
    """Card 3 when no agent used logs token counts (Cursor keeps none): the prompts sent instead."""
    n, days = st["prompts"], max(1, st["window"]["active_days"])
    body = (f'<div class="label" style="color:#f5edfe">Prompts</div>'
            f'<div style="display:flex;flex-direction:column;gap:12px"><h1 style="font-size:280px;line-height:.88;letter-spacing:-.06em">{num(compact(n))}</h1>'
            f'<p style="font-size:44px;font-weight:500;line-height:1.22">prompts sent to your agents since {esc(nice_date(st["window"]["from"]))}.</p></div>'
            f'<div>{shelf(n / 25)}<div style="width:936px;height:8px;border-radius:4px;background:#ffffff"></div></div>'
            f'<p style="font-size:60px;font-weight:700;line-height:1.05;letter-spacing:-.02em;max-width:900px;text-wrap:balance">'
            f'About {n / days:,.0f} a day, every day you showed up.</p>'
            f'<div class="mono" style="font-size:24px;color:#f5edfe;border-top:2px solid #b886f7;padding-top:24px">'
            f'{esc(st["agents"][0]["name"])} doesn\'t log token counts on this computer</div>')
    return frame(3, year, "#8430d6", "#ffffff", "#ffffff", "white", body, gap=32, sample=bool(st.get("sample")))


def code_bars(added: int, match: dict, soft: str) -> str:
    """Your agents' lines against the famous codebase (or pair) they out-wrote, on one scale."""
    mx = max(added, match["lines"]) or 1
    shades = ["rgba(255,255,255,.78)", "rgba(255,255,255,.5)"]
    segs = "".join(f'<div style="height:30px;width:{100 * p["lines"] / mx:.2f}%;background:{shades[i % 2]};'
                   f'border-radius:{"8px 0 0 8px" if i == 0 else "0 8px 8px 0"}"></div>' for i, p in enumerate(match["match"]))
    names = " + ".join(f'{p["name"]} ({p["year"]})' for p in match["match"])
    return (f'<div style="display:flex;flex-direction:column;gap:20px">'
            f'<div style="display:flex;flex-direction:column;gap:10px"><div class="mono" style="display:flex;justify-content:space-between;gap:16px;font-size:24px">'
            f'<span>Your agents</span><span>{num(commas(added))}</span></div>'
            f'<div style="height:30px;width:{100 * added / mx:.2f}%;background:#ffffff;border-radius:8px"></div></div>'
            f'<div style="display:flex;flex-direction:column;gap:10px"><div class="mono" style="display:flex;justify-content:space-between;gap:16px;font-size:24px;color:{soft}">'
            f'<span>{esc(names)}</span><span>{num(commas(match["lines"]))}</span></div>'
            f'<div style="display:flex;gap:3px">{segs}</div></div></div>')


def card_lines(st: dict, year: str) -> str:
    """The number, the files, and the famous code it beats (or the top languages when it beats none)."""
    ln, w = st["lines"], st.get("world") or {}
    bg = "#375cf5" if st["type"]["key"] == "architect" else "#0c6b41"
    soft = "#e8f0ff" if bg == "#375cf5" else "#e7f7ef"
    line = "rgba(255,255,255,.3)"
    added = ln["added"]
    big = ("+" + commas(added)) if added < 1_000_000 else ("+" + compact(added))
    parts = [f'<div class="label" style="color:{soft}">Lines written for you</div>'
             f'<div style="display:flex;flex-direction:column;gap:14px">'
             f'<h1 style="font-size:{fit_size(big, 936, 220, 0.6)}px;line-height:.9;letter-spacing:-.05em">{num(big)}</h1>'
             f'<p style="font-size:42px;font-weight:500;line-height:1.22">lines your agents wrote, across {commas(ln["files"])} files.</p></div>']
    code = w.get("code")
    if code and "fraction" not in code:
        sentence = esc(code["sentence"])
        for name in {p["name"] for p in code["match"]} | {"Apollo 11", "moon-landing"}:
            sentence = sentence.replace(esc(name), esc(name).replace(" ", "&nbsp;").replace("-", "&#8209;"))
        parts.append(f'<div style="display:flex;flex-direction:column;gap:18px;border-top:2px solid {line};padding-top:32px">'
                     f'<p style="font-size:68px;font-weight:700;line-height:1.02;letter-spacing:-.03em;text-wrap:balance">{sentence}</p>'
                     f'{source_tag("code", soft)}</div>')
    elif ln["langs"]:
        total = sum(x["lines"] for x in ln["langs"]) or 1
        langs = " · ".join(f'{esc(x["name"])} {pct(x["lines"] / total)}' for x in ln["langs"][:3])
        parts.append(f'<div class="mono" style="font-size:28px;border-top:2px solid {line};padding-top:28px">{langs}</div>')
    return frame(4, year, bg, "#ffffff", "#ffffff", "white", "".join(parts), gap=48, sample=bool(st.get("sample")))


def clock_svg(hours: list[int], total: int, peak: int, size: int = 440) -> str:
    mx = max(hours) or 1
    bars = []
    for h, c in enumerate(hours):
        a = 2 * math.pi * h / 24 - math.pi / 2
        r0, r1 = 132.0, 132.0 + (3 + 150 * c / mx if c else 3)
        color = "#ffffff" if h == peak and c else ("#6883f8" if c else "#2e3238")
        bars.append(f'<line x1="{300 + r0 * math.cos(a):.1f}" y1="{300 + r0 * math.sin(a):.1f}" x2="{300 + r1 * math.cos(a):.1f}" '
                    f'y2="{300 + r1 * math.sin(a):.1f}" stroke="{color}" stroke-width="22" stroke-linecap="round"/>')
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 600 600" role="img" aria-label="Prompts by hour of the day, peak at {hour_label(peak)}" '
            f'style="display:block">{"".join(bars)}'
            f'<g font-family="Geist Mono, monospace" font-size="20" fill="#8a93a1" text-anchor="middle">'
            f'<text x="300" y="200">00</text><text x="406" y="307">06</text><text x="300" y="414">12</text><text x="194" y="307">18</text></g>'
            f'<text x="300" y="304" fill="#ffffff" font-family="BDO Grotesk, Arial, sans-serif" font-size="{52 if total < 100000 else 40}" '
            f'font-weight="700" text-anchor="middle">{commas(total)}</text>'
            f'<text x="300" y="338" fill="#aab2bf" font-family="Geist Mono, monospace" font-size="18" text-anchor="middle" letter-spacing="2">PROMPTS</text></svg>')


def hours_text(h: float) -> str:
    """Time for a card, never rounded up: '227 hours', '4.6 hours', '40 minutes'."""
    if h >= 10:
        return f"{commas(int(h))} hours"
    if h >= 1:
        return f"{h:g} hour{'s' if h != 1 else ''}"
    return f"{max(1, int(h * 60))} minutes"


def card_clock(st: dict, year: str) -> str:
    c, sk, w, tm = st["clock"], st["streak"], st.get("world") or {}, st.get("time") or {}
    peak = c["peak_hour"]
    late = pct(c["after_6pm"])
    streak = f'{sk["longest"]} day{"s" if sk["longest"] != 1 else ""}'
    run = ("Longest agent run", duration(w["longest"]["seconds"])) if "longest" in w else None
    if tm.get("hours", 0) >= 1:
        # time is the headline, as minutes listened is Spotify's; the peak hour moves into the sentence
        if not c["after_6pm"]:
            tail = " Not one prompt after 6 PM."
        elif c["after_6pm"] >= 0.3:
            tail = f' <span style="color:#6883f8">{late}</span> of your prompts came after 6 PM.'
        else:
            tail = ""
        big = hours_text(tm["hours"])
        line = (f'with your agents since {esc(nice_date(st["window"]["from"]))}. About {hours_text(tm["per_day"])} a day, '
                f'busiest at <span style="white-space:nowrap">{hour_label(peak)}</span>.{tail}')
        stats = [("Longest day", hours_text(tm["longest_day_h"])), ("Longest streak", streak),
                 run or ("Busiest day", esc(nice_date(sk["busiest_day"])))]
        cells = "".join(f'<div class="stat"><span class="k" style="color:#aab2bf">{k}</span><span class="v" style="font-size:48px;white-space:nowrap">{v}</span></div>'
                        for k, v in stats)
        body = (f'<div class="label" style="color:#6883f8">Your time</div>'
                f'<h1 style="font-size:{fit_size(big, 936, 180, 0.56)}px;line-height:.9;letter-spacing:-.05em">{num(big)}</h1>'
                f'<p style="font-size:40px;font-weight:500;line-height:1.25;max-width:920px">{line}</p>'
                f'<div style="display:flex;justify-content:center">{clock_svg(st["hours"], st["prompts"], peak)}</div>'
                f'<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:28px;border-top:2px solid #2e3238;padding-top:24px">{cells}</div>')
        return frame(5, year, "#000000", "#ffffff", "#aab2bf", "white", body, gap=28, sample=bool(st.get("sample")))
    if not c["after_6pm"]:
        line = "was your peak hour. And not one prompt after 6 PM: office hours, strictly kept."
    elif c["after_6pm"] >= 0.3:
        tail = f", and {commas(c['after_midnight'])} after midnight." if c["after_midnight"] else "."
        line = f'was your peak hour. Then you kept going: <span style="color:#6883f8">{late}</span> of your prompts came after 6 PM{tail}'
    else:
        line = f'was your peak hour. You kept it civilised: only <span style="color:#6883f8">{late}</span> of your prompts came after 6 PM.'
    stats = [("Longest streak", streak), ("Busiest day", esc(nice_date(sk["busiest_day"]))),
             run or ("Prompts that day", commas(sk["busiest_prompts"]))]
    cells = "".join(f'<div class="stat"><span class="k" style="color:#aab2bf">{k}</span><span class="v" style="font-size:48px;white-space:nowrap">{v}</span></div>'
                    for k, v in stats)
    body = (f'<div class="label" style="color:#6883f8">Your clock</div>'
            f'<h1 style="font-size:180px;line-height:.9;letter-spacing:-.05em">{hour_label(peak)}</h1>'
            f'<p style="font-size:40px;font-weight:500;line-height:1.25;max-width:920px">{line}</p>'
            f'<div style="display:flex;justify-content:center">{clock_svg(st["hours"], st["prompts"], peak)}</div>'
            f'<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:28px;border-top:2px solid #2e3238;padding-top:24px">{cells}</div>')
    return frame(5, year, "#000000", "#ffffff", "#aab2bf", "white", body, gap=28, sample=bool(st.get("sample")))


def fun_facts(st: dict) -> list[tuple[str, str]]:
    f, ln = st["fun"], st["lines"]
    facts = []
    if f["first_word"] and f["first_word"][1] >= 5:
        facts.append((f"“{f['first_word'][0]}”", f"Your favourite first word. {commas(f['first_word'][1])} prompts start with it."))
    facts.append(manners(f))
    name = skill_label(f)
    if name:
        of = f", one of {commas(f['skills_used'])} you used" if f.get("skills_used", 0) > 1 else ""
        facts.append((commas(f["top_skill"][1]), f"Runs of {name}, your go-to skill{of}."
                      if not f.get("top_skill_hidden") else f"Runs of your go-to skill{of}. Its name stays with you."))
    if f["no_not_that"] >= 3:
        facts.append((commas(f["no_not_that"]), "Times you stopped or redirected the agent. No, not that."))
    edits = {x["name"]: x["edits"] for x in ln["edits"]}
    code = [(k, v) for k, v in edits.items() if k not in ("Markdown", "JSON", "YAML", "TOML", "Text", "CSV", "XML", "Other")]
    md = edits.get("Markdown", 0)
    if code and md >= 20 and md >= code[0][1]:
        facts.append((commas(md), f"Markdown edits, vs {commas(code[0][1])} in {code[0][0]}. Docs before code."))
    if f["subagents"] >= 5:
        facts.append((commas(f["subagents"]), "Subagents sent off to work in parallel."))
    if f["plans"] >= 2:
        facts.append((commas(f["plans"]), "Plans approved before the agent touched any code."))
    if f["clears"] >= 5:
        facts.append((commas(f["clears"]), "Times you hit /clear. Fresh start, clean slate."))
    if f["shell_runs"] >= 20 and f["top_shell"]:
        facts.append((compact(f["shell_runs"]), f"Shell commands your agents ran. Favourite: {f['top_shell'][0]}."))
    if f["questions"] >= 10:
        facts.append((commas(f["questions"]), "Prompts that asked a question. Curious mind."))
    if st["projects"] >= 3:
        facts.append((commas(st["projects"]), "Projects you brought an agent into."))
    if code and len(facts) < 4:
        facts.append((commas(code[0][1]), f"{code[0][0]} edits. Your agents' first language."))
    if len(facts) < 4:
        facts.append((commas(st["window"]["active_days"]), "Days you opened an agent and got to work."))
    return facts[:4]


def manners(f: dict) -> tuple[str, str]:
    """Always on the fun card: pleases and thank-yous, whatever the count."""
    p, t = f["please"], f["thanks"]
    ty = f"{commas(t)} thank-you{'s' if t != 1 else ''}" if t else "not one thank-you"
    if p:
        return commas(p), f"Time{'s' if p != 1 else ''} you said please to an AI, and {ty}."
    if t:
        return commas(t), f"Thank-you{'s' if t != 1 else ''} sent to an AI, and not one please."
    return "0", "Pleases or thank-yous. Straight to business."


def keep_whole(text: str) -> str:
    """A line never breaks inside thank-you or go-to; a long skill name still may."""
    return re.sub(r"\b(thank-yous?|go-to)\b", r'<span style="white-space:nowrap">\1</span>', text, flags=re.I)


def skill_label(f: dict) -> str | None:
    """The go-to skill's name for a card, or None when there isn't one worth a tile; --hide-skill keeps the name off."""
    top = f.get("top_skill")
    if not top or top[1] < 3:
        return None
    return "a skill of your own" if f.get("top_skill_hidden") else top[0]


def card_fun(st: dict, year: str) -> str:
    tiles = [("#e8f0ff", "#2749d4"), ("#fdf3e1", "#96600a"), ("#e7f7ef", "#0c6b41")]
    f = st["fun"]
    mine = manners(f)
    rest = [x for x in fun_facts(st) if x != mine][:2]
    altman = ("Sam Altman says these cost OpenAI tens of millions of dollars. "
              + ("You chipped in." if f["please"] or f["thanks"] else "You saved them a fortune."))
    wide = (f'<div style="background:#f5edfe;border-radius:28px;padding:36px;display:grid;grid-template-columns:auto minmax(0,1fr);gap:32px;align-items:center">'
            f'<span style="font-size:{fit_size(mine[0], 300, 140, 0.6)}px;font-weight:700;line-height:.9;letter-spacing:-.04em;color:#8430d6;white-space:nowrap">{esc(mine[0])}</span>'
            f'<span style="display:flex;flex-direction:column;gap:12px"><span style="font-size:32px;font-weight:600;line-height:1.2">{keep_whole(esc(mine[1]))}</span>'
            f'<span style="font-size:26px;font-weight:500;line-height:1.3;color:#5a1f96">{keep_whole(esc(altman))}</span>{source_tag("altman", "#8430d6")}</span></div>')
    cells = []
    for (big, text), (bg, fg) in zip(rest, tiles):
        cells.append(f'<div style="background:{bg};border-radius:28px;padding:36px;display:flex;flex-direction:column;gap:16px;min-width:0">'
                     f'<span style="font-size:{fit_size(big, 372, 112, 0.6)}px;font-weight:700;line-height:.95;letter-spacing:-.04em;color:{fg};white-space:nowrap">{esc(big)}</span>'
                     f'<span style="font-size:30px;font-weight:500;line-height:1.25;overflow-wrap:anywhere">{keep_whole(esc(text))}</span></div>')
    body = (f'<div class="label" style="color:#4e5768">Fun facts</div>'
            f'<h1 style="font-size:104px;line-height:.95;letter-spacing:-.04em">The little things</h1>{wide}'
            f'<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px">{"".join(cells)}</div>')
    return frame(6, year, "#fafafb", "#1c1d1f", "#4e5768", "dark", body, gap=32, sample=bool(st.get("sample")))


def card_summary(st: dict, year: str) -> str:
    t, w = st["type"], st.get("world") or {}
    th = THEMES[t["key"]]
    tok = st["tokens"].get("output", 0)
    added = st["lines"]["added"]
    f = st["fun"]
    rank = w.get("rank")
    stats = [("Top agent", st["agents"][0]["name"]),
             ("Top model", st["models"][0]["name"]) if st["models"] else ("Sessions", commas(st["sessions"])),
             ("Tokens written", compact(tok)) if tok else ("Prompts", commas(st["prompts"])),
             ("Lines added", commas(added) if added < 1_000_000 else compact(added)),
             ("Time with agents", hours_text(st["time"]["hours"])) if (st.get("time") or {}).get("hours", 0) >= 1
             else ("Peak hour", hour_label(st["clock"]["peak_hour"])), ("Top language", st["lines"]["top_lang"] or "—")]
    cells = "".join(f'<div class="stat" style="border-top:2px solid #2e3238;padding-top:16px;gap:6px"><span class="k" style="color:#aab2bf">{esc(k)}</span>'
                    f'<span class="v" style="font-size:{fit_size(v, 448, 48, 0.58)}px">{num(esc(v))}</span></div>' for k, v in stats)
    w0 = st["window"]
    agents = ", ".join(a["name"] for a in st["agents"])
    meta = [[f'{nice_date(w0["from"])} – {nice_date(w0["to"], True)}', f"from local {agents} logs", "self-reported"]]
    life = st.get("lifetime") or {}
    if life.get("first_use"):
        since = datetime.fromtimestamp(life["first_use"]).strftime("%Y-%m-%d")
        bits = [f"Claude Code since {nice_date(since, True)}"]
        if life.get("launches"):
            bits.append(f"{commas(life['launches'])} launches")
        if life.get("projects"):
            bits.append(f"{commas(life['projects'])} projects")
        meta.append(bits)
    # each piece stays whole when a long agent list wraps the line
    meta = [" · ".join(f'<span style="white-space:nowrap">{esc(b)}</span>' for b in line) for line in meta]
    name_size = 72 if len(t["name"]) <= 12 else 56
    body = (f'<h1 style="font-size:64px;line-height:1;letter-spacing:-.035em">My {esc(w0["to"][:4])} with AI agents</h1>'
            f'<div style="background:{th["bg"]};color:{th["fg"]};border-radius:32px;padding:28px 36px;display:flex;justify-content:space-between;align-items:center;gap:24px">'
            f'<div style="display:flex;flex-direction:column;gap:10px;min-width:0"><span class="mono" style="font-size:22px;font-weight:500;letter-spacing:.09em;'
            f'text-transform:uppercase;color:{th["label"]}">My type</span>'
            f'<span style="font-size:{name_size}px;font-weight:700;line-height:.95;letter-spacing:-.035em">The {esc(t["name"])}</span></div>'
            f'{ILLUSTRATIONS[t["key"]](th, 120, 240)}</div>'
            + (rank_badge(rank["top"], "of Claude Code developers, by daily usage", "claude_cost") if rank else "")
            + f'<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:40px;row-gap:20px">{cells}</div>'
            f'<div class="mono" style="font-size:20px;color:#8a93a1;line-height:1.5">{"<br>".join(meta)}</div>')
    return frame(7, year, "#000000", "#ffffff", "#aab2bf", "white", body, gap=32, sample=bool(st.get("sample")))


CARDS = [("type", card_type), ("model", card_model), ("tokens", card_tokens), ("lines", card_lines),
         ("clock", card_clock), ("fun", card_fun), ("summary", card_summary)]


def caption(st: dict) -> str:
    """One caption for the post, whether it carries one card or the whole carousel; the link lives here because
    LinkedIn hides link previews on image posts."""
    t, ln, w = st["type"], st["lines"], st.get("world") or {}
    out = int(st["tokens"].get("output", 0))
    agent = st["agents"][0]
    if st["models"]:
        top = st["models"][0]
        facts = [f"{top['name']} wrote {pct(top['share'])} of my agent's replies."]
    else:
        facts = [f"{agent['name']} took {pct(agent['share'])} of my prompts."]
    code = w.get("code")
    made = (code["sentence"][0].lower() + code["sentence"][1:].rstrip(".") if code and "fraction" not in code
            else f"{commas(ln['added'])} lines of code")
    typing = w.get("typing")
    if out:
        human = f" ({typing['span']} of full-time typing for a person)" if typing and typing["hours"] >= 40 else ""
        facts.append(f"Since {nice_date(st['window']['from'])} my agents wrote {compact(out)} tokens{human} and {made}.")
    else:
        facts.append(f"Since {nice_date(st['window']['from'])} my agents wrote {made}, from {commas(st['prompts'])} prompts.")
    tm = st.get("time") or {}
    if tm.get("hours", 0) >= 1:
        facts.append(f"I spent {hours_text(tm['hours'])} with them, about {hours_text(tm['per_day'])} a day.")
    if "rank" in w:
        facts.append(f"Top {w['rank']['top']}% of Claude Code developers by daily usage (est.).")
    near = f", a hair from The {t['near_name']}" if t.get("near_name") else ""
    return (f"My {st['window']['to'][:4]} with AI agents: I'm The {t['name']}{near}. {TAGLINES[t['key']]}\n\n"
            + " ".join(facts)
            + "\n\nWhat kind of AI coder are you? Get yours at wrapped.hireprise.com #AgentWrapped")


def render_cards(st: dict) -> list[tuple[str, str]]:
    year = st["window"]["to"][2:4]
    return [(name, fn(st, year)) for name, fn in CARDS]


def page(title: str, body: str, extra_css: str = "", fonts: str | None = None) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{esc(title)}</title>'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<style>{fonts if fonts is not None else font_css()}\n{CSS}\n{extra_css}</style></head><body>{body}</body></html>')


def card_page(name: str, card: str, fonts: str) -> str:
    return page(f"Agent Wrapped: {name}", card, "html,body{margin:0;background:#000}", fonts)


def deck_page(cards: list[tuple[str, str]], fonts: str) -> str:
    css = "@page{size:1080px 1350px;margin:0}html,body{margin:0}.card{break-after:page;page-break-after:always}"
    return page("Agent Wrapped carousel", "".join(c for _, c in cards), css, fonts)
