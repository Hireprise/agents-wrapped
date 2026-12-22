"""report.html: the seven cards at a glance with their PNGs, one caption for the post, and how the numbers were counted."""
from __future__ import annotations

import json
from datetime import datetime

from aw_cards import THEMES, TAGLINES, commas, esc, logo, nice_date, page
from aw_world import SOURCES, duration
from pp_common import DIM_LABEL, DIMENSIONS, SUBSKILLS
from pp_profile import LEVEL_NAMES

TITLES = {"type": "Your type", "model": "Your model", "tokens": "Tokens", "lines": "Lines written for you",
          "clock": "Your time", "fun": "Fun facts", "summary": "Summary"}

LEVEL_TEXT = {1: "The AI drives; you accept or re-ask.", 2: "You give basic context and check some results.",
              3: "You name the target and what done means, check most changes, and correct with specifics.",
              4: "You plan larger work, keep checkpoints matched to risk, and diagnose failures.",
              5: "Level 4 habits plus a setup that makes parallel agents safe, and you own the result."}
SUB_TEXT = {"framing": "Sets the work up: target, constraints, what done means, a plan for big work.",
            "verification": "Checks what came back and recovers well when it fails.",
            "judgement": "Keeps control in proportion to risk, steers with specifics, builds tooling around the agent.",
            "ownership": "Understands and takes charge of what the agent wrote."}

CSS = """
html,body{margin:0;background:#f5f6f8;color:#1c1d1f;font-family:'BDO Grotesk','Helvetica Neue',Arial,sans-serif}
a{color:inherit}
a.frame,a.frame *{text-decoration:none}
.wrap{max-width:1296px;margin:0 auto;padding:40px 32px 80px}
header.site{display:flex;justify-content:space-between;align-items:center;gap:24px;flex-wrap:wrap}
header.site img{height:30px;display:block}
.note{font-family:'Geist Mono',monospace;font-size:13px;color:#4e5768;letter-spacing:.04em}
.hero{margin:56px 0 40px;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:32px;align-items:end}
.hero h1{margin:0;font-size:64px;line-height:1;letter-spacing:-.035em;font-weight:700}
.hero p{margin:16px 0 0;font-size:20px;line-height:1.5;color:#4e5768;max-width:640px;font-weight:500}
.actions{display:flex;gap:12px;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;gap:8px;height:44px;padding:0 18px;border-radius:999px;border:1.5px solid #d3d8df;
  background:#fff;color:#1c1d1f;font:500 15px 'BDO Grotesk',Arial,sans-serif;text-decoration:none;cursor:pointer;white-space:nowrap}
.btn:hover{border-color:#848c9a}
.btn.primary{background:#375cf5;border-color:#375cf5;color:#fff}
.btn.primary:hover{background:#2749d4;border-color:#2749d4}
.btn:focus-visible{outline:3px solid #375cf5;outline-offset:2px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(380px,1fr));gap:40px 32px}
.item{display:flex;flex-direction:column;gap:14px;min-width:0}
.frame{width:380px;height:475px;border-radius:14px;overflow:hidden;box-shadow:0 1px 2px rgb(16 25 40/.06),0 18px 40px -16px rgb(30 45 90/.28);
  display:block;position:relative}
.frame .card{transform:scale(.35185);transform-origin:top left}
.meta{display:flex;justify-content:space-between;align-items:center;gap:12px;width:380px}
.meta h2{margin:0;font-size:17px;font-weight:600}
.meta .num{font-family:'Geist Mono',monospace;font-size:13px;color:#646e7e;margin-right:8px}
.post{margin:8px 0 40px;max-width:820px;background:#fff;border:1px solid #e4e7ec;border-radius:16px;padding:20px 24px}.post-head{display:flex;justify-content:space-between;align-items:center;gap:16px}.post h2{margin:0;font-size:20px}.post p{margin:12px 0 8px;font-size:16px;line-height:1.55;color:#1c1d1f;white-space:pre-line}.post .hint{font-size:13px;color:#646e7e}
.row{display:flex;gap:8px;flex-wrap:wrap}
.row .btn{height:36px;font-size:14px;padding:0 14px}
section.world{margin-top:72px;max-width:880px}section.world h2{margin:0 0 8px;font-size:28px;letter-spacing:-.02em}
section.world>p{margin:0 0 20px;color:#4e5768;font-size:16px;line-height:1.6}section.world ul{margin:0;padding:0;list-style:none;display:grid;gap:14px}
section.world li{font-size:15px;line-height:1.6;border-top:1px solid #e5e7eb;padding-top:14px}section.world a{color:#375cf5}
section.world .src{display:block;color:#646e7e;font-size:13px}
section.how{margin-top:72px;display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:32px}
section.how h3{margin:0 0 10px;font-size:18px}
section.how p,section.how li{font-size:15px;line-height:1.6;color:#4e5768}
section.how ul{margin:0;padding-left:18px}
section.eval{margin-top:72px;background:#fff;border:1px solid #e4e7ec;border-radius:20px;padding:36px 36px 32px}
.eval-head{display:flex;justify-content:space-between;align-items:flex-start;gap:24px;flex-wrap:wrap}
.eval-head h2{margin:0;font-size:30px;letter-spacing:-.02em;font-weight:700}
.eval-head p{margin:8px 0 0;font-size:15px;line-height:1.55;color:#4e5768;max-width:640px}
.pill{font-family:'Geist Mono',monospace;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:#4e5768;
  border:1px solid #d3d8df;border-radius:999px;padding:6px 12px;white-space:nowrap}
.eval-top{display:grid;grid-template-columns:minmax(240px,320px) minmax(0,1fr);gap:24px;margin-top:28px}
.level{border-radius:14px;background:#f5f6f8;padding:22px 22px 20px}
.level .k{font-family:'Geist Mono',monospace;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:#646e7e}
.level .v{font-size:44px;font-weight:700;letter-spacing:-.03em;margin:8px 0 4px;line-height:1}
.level .v small{font-size:22px;font-weight:600;letter-spacing:-.01em;margin-left:8px;color:#1c1d1f}
.level p{margin:8px 0 0;font-size:14px;line-height:1.5;color:#4e5768}
.subs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.sub{border:1px solid #e4e7ec;border-radius:14px;padding:16px 16px 14px}
.sub .top{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.sub b{font-size:16px;text-transform:capitalize}
.sub .n{font-family:'Geist Mono',monospace;font-size:14px;color:#1c1d1f}
.sub p{margin:8px 0 0;font-size:13px;line-height:1.45;color:#646e7e}
.bar{height:6px;border-radius:999px;background:#e4e7ec;overflow:hidden;margin-top:10px}
.bar i{display:block;height:100%;background:#375cf5;border-radius:999px}
.bar.low i{opacity:.45}
.dims{margin-top:28px;display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:4px 48px}
.dim{display:grid;grid-template-columns:minmax(0,1fr) 140px 96px;gap:14px;align-items:center;padding:10px 0;border-bottom:1px solid #eef0f3}
.dim .name{font-size:15px}
.dim .name span{font-family:'Geist Mono',monospace;font-size:12px;color:#848c9a;margin-right:8px}
.dim .bar{margin:0}
.dim .sc{font-family:'Geist Mono',monospace;font-size:13px;color:#1c1d1f;text-align:right;white-space:nowrap}
.dim .sc em{font-style:normal;color:#848c9a}
.stack{margin-top:28px;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.6fr) minmax(0,1fr);gap:28px}
.stack h3{margin:0 0 12px;font-family:'Geist Mono',monospace;font-size:12px;font-weight:500;letter-spacing:.06em;text-transform:uppercase;color:#646e7e}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{border:1px solid #e4e7ec;border-radius:999px;padding:6px 12px;font-size:14px;white-space:nowrap}
.chip em{font-style:normal;font-family:'Geist Mono',monospace;font-size:12px;color:#848c9a;margin-left:6px}
.stack .none{font-size:14px;color:#848c9a}
.eval-foot{margin-top:22px;font-size:14px;line-height:1.6;color:#4e5768}
@media (max-width:820px){section.eval{padding:24px 20px}.eval-top,.subs,.stack{grid-template-columns:1fr}.dims{grid-template-columns:1fr}.dim{grid-template-columns:minmax(0,1fr) 80px 84px}}
code{font-family:'Geist Mono',monospace;font-size:13px;background:#e4e7ec;border-radius:4px;padding:1px 5px}
.toast{position:fixed;left:50%;bottom:28px;transform:translateX(-50%);background:#1c1d1f;color:#fff;padding:10px 18px;border-radius:999px;
  font-size:14px;opacity:0;transition:opacity .2s;pointer-events:none}
.toast.on{opacity:1}
@media (max-width:820px){.hero{grid-template-columns:1fr}.hero h1{font-size:44px}}
@media (max-width:440px){.frame{width:300px;height:375px}.frame .card{transform:scale(.27778)}.meta{width:300px}}
"""

JS = """
function copyText(t){if(navigator.clipboard&&window.isSecureContext!==false){return navigator.clipboard.writeText(t).catch(function(){fallback(t)})}fallback(t);return Promise.resolve()}
function fallback(t){var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();try{document.execCommand('copy')}catch(e){}a.remove()}
function toast(m){var el=document.getElementById('toast');el.textContent=m;el.classList.add('on');setTimeout(function(){el.classList.remove('on')},1600)}
document.addEventListener('click',function(e){var b=e.target.closest('[data-copy]');if(!b)return;copyText(CAPTION).then(function(){toast('Caption copied')})});
"""


def stack_block(stack: dict | None) -> str:
    """Languages from the agents' edits, technologies from the projects' dependency files, tools from commands run."""
    if not stack:
        return ""

    def chips(items, none):
        return f'<div class="chips">{"".join(items)}</div>' if items else f'<p class="none">{none}</p>'

    langs = [f'<span class="chip">{esc(x["name"])}<em>{round(100 * x["share"])}%</em></span>' for x in stack["languages"][:6]]
    techs = [f'<span class="chip">{esc(x["name"])}<em>{round(100 * x["share"])}%</em></span>'
             for x in stack["technologies"] if x["kind"] != "build"][:12]
    tools = [f'<span class="chip">{esc(x["name"])}<em>{commas(x["runs"])}</em></span>' for x in stack["tools"][:8]]
    return ('<div class="stack">'
            f'<div><h3>Languages · share of lines</h3>{chips(langs, "No code edits seen.")}</div>'
            f'<div><h3>Frameworks and services · share of {"edits" if stack.get("share_basis") == "edits" else "prompts"}</h3>'
            f'{chips(techs, "None found: the project folders are gone or have no dependency files.")}</div>'
            f'<div><h3>Tools your agents ran · runs</h3>{chips(tools, "No commands seen.")}</div></div>')


def evaluation_section(ev: dict | None) -> str:
    """The private AI-fluency profile: Pairprint's scorecard, kept for the person's HirePrise profile and never on a card."""
    if not ev:
        return ""
    c = ev["scorecard"]
    lv = c.get("level") or {}
    if lv.get("value"):
        level = (f'<div class="v">L{lv["value"]}<small>{esc(LEVEL_NAMES[lv["value"]])}</small></div>'
                 f'<p>{esc(LEVEL_TEXT[lv["value"]])}</p><p>{esc(lv.get("basis") or "")}'
                 f'{esc(". Capped: " + lv["note"]) if lv.get("note") else ""}.</p>')
    else:
        level = '<div class="v">Not yet</div><p>A level needs at least 5 small-or-larger tasks, and fewer were seen in this window.</p>'
    subs = []
    for name in SUBSKILLS:
        v = (c.get("subskills") or {}).get(name)
        n = f"{v:.1f} / 4" if v is not None else "not enough"
        width = round(100 * v / 4) if v is not None else 0
        subs.append(f'<div class="sub"><div class="top"><b>{esc(name)}</b><span class="n">{n}</span></div>'
                    f'<div class="bar"><i style="width:{width}%"></i></div><p>{esc(SUB_TEXT[name])}</p></div>')
    dims = []
    for i, d in enumerate(DIMENSIONS, 1):
        x = (c.get("dimensions") or {}).get(d) or {}
        score, conf = x.get("score"), x.get("confidence")
        sc = (f'{score}<em> · {esc(conf)}</em>' if score is not None else '<em>too few</em>')
        dims.append(f'<div class="dim"><div class="name"><span>D{i}</span>{esc(DIM_LABEL[d])}</div>'
                    f'<div class="bar{" low" if conf == "low" else ""}"><i style="width:{score or 0}%"></i></div>'
                    f'<div class="sc">{sc}</div></div>')
    labels = c.get("labels") or {}
    tasks = (c.get("window") or {}).get("tasks", 0)
    if ev["method"] == "labelled":
        how = (f'Scored on {commas(tasks)} tasks, with {round(100 * labels.get("model_share_in_tasks", 0))}% of your turns labelled by '
               'your own model (Sharpen) and the rest read by rules.')
    else:
        how = (f'Scored by rules alone on {commas(tasks)} tasks. Ask your agent to <b>sharpen</b> your Wrapped and it labels up to 300 '
               'of your turns for a firmer read; the turns go to your own model provider, as your prompts already do.')
    return ('<section class="eval"><div class="eval-head"><div><h2>Your AI-fluency profile</h2>'
            '<p>How you work with AI agents, scored on eight dimensions (0–100) and a five-step level ladder. '
            'It describes the sessions seen, not you, and it is never put on a card.</p></div>'
            '<span class="pill">Private · stays on this computer</span></div>'
            f'<div class="eval-top"><div class="level"><div class="k">Fluency level</div>{level}</div>'
            f'<div class="subs">{"".join(subs)}</div></div>'
            f'<div class="dims">{"".join(dims)}</div>{stack_block(ev.get("stack"))}'
            f'<p class="eval-foot">{how} Saved in <code>evaluation.json</code> as numbers and names from fixed lists, for your HirePrise '
            'profile once uploading exists; you choose then whether anyone else sees it.</p></section>')


def world_section(st: dict) -> str:
    """Every comparison with the world, with its source and what was estimated; dollars appear only here, never on a card."""
    w, p = st.get("world") or {}, st.get("pace") or {}
    rows = []
    if "typing" in w:
        rows.append(("Typing", f'{commas(w["typing"]["hours"])} hours ({esc(w["typing"]["span"])}) at 52 words a minute, 2,080 working hours a year. '
                     'Tokens become words at 0.58 a token for Claude models and 0.75 for others, the low end, so the hours are not inflated.', "typing"))
    if "wikipedia" in w:
        rows.append(("Wikipedia", f'Cache reads turned into words the same way: {w["wikipedia"]["times"]:g} times the 5 billion words of English Wikipedia.', "wikipedia"))
    if "code" in w:
        rows.append(("Code", f'{commas(st["lines"]["added"])} lines added against {commas(w["code"]["lines"])} lines of released source '
                     f'({esc(" + ".join(m["name"] for m in w["code"]["match"]))}), every line of every source file counted.', "code"))
    if "team" in w:
        top = f' Estimated top {w["team"]["top"]}%, from a log-normal fitted to that median and mean.' if w["team"].get("top") else ""
        rows.append(("Team", f'{commas(w["team"]["lines_per_week"])} lines a week, against Cursor\'s median developer at 712.{top}', "cursor"))
    if p.get("claude_value_usd"):
        rank = f' Estimated top {w["rank"]["top"]}%, from a log-normal through that average and 90th percentile.' if "rank" in w else ""
        rows.append(("Usage", f'Your Claude Code tokens at API list prices: about ${p["claude_value_usd"]:,.0f}, or ${p["claude_value_per_day"]:,.2f} '
                     f'a day over {commas(p["claude_active_days"])} active days, against about $13 for the average developer. '
                     f'A subscription costs less; this is a measure of usage, not a bill.{rank}', "claude_cost"))
    if "longest" in w or "turn" in w:
        at = st.get("agent_time") or {}
        rows.append(("Agent time", f'Each prompt timed to the agent\'s last step before your next one, a pause over 30 minutes ending it: '
                     f'{commas(round(at.get("hours", 0)))} hours over {commas(at.get("turns", 0))} prompts, median {duration(at.get("median_claude_s", 0))}, '
                     f'longest {duration(at.get("longest_claude_s", 0))}.', "turns"))
    rows.append(("Manners", "Your please and thank-you counts, beside Sam Altman's estimate of what they cost OpenAI.", "altman"))
    items = "".join(f'<li><b>{esc(k)}</b>: {v} <a href="{esc(SOURCES[src][2])}" target="_blank" rel="noopener">{esc(SOURCES[src][0])}</a>'
                    f'<span class="src">{esc(SOURCES[src][1])}</span></li>' for k, v, src in rows)
    return ('<section class="world"><h2>Compared with the world</h2><p>The cards compare you with published numbers. '
            'Here is each comparison, where its number comes from, and what was estimated.</p>'
            f'<ul>{items}</ul></section>')


def render_report(st: dict, cards: list[tuple[str, str]], cap: str, pngs: dict[str, str], pdf: str | None,
                  fonts: str) -> str:
    w = st["window"]
    agents = ", ".join(a["name"] for a in st["agents"])
    items = []
    for i, (name, card) in enumerate(cards, 1):
        png = pngs.get(name)
        frame = (f'<a class="frame" href="{esc(png)}" target="_blank" title="Open the full-size PNG">{card}</a>' if png
                 else f'<div class="frame">{card}</div>')
        dl = f'<a class="btn" href="{esc(png)}" download>Download PNG</a>' if png else ""
        items.append(f'<div class="item">{frame}<div class="meta"><h2><span class="num">{i:02d}</span>{esc(TITLES[name])}</h2></div>'
                     f'<div class="row">{dl}</div></div>')
    pdf_btn = f'<a class="btn primary" href="{esc(pdf)}" download>Download the carousel (PDF)</a>' if pdf else ""
    folder = '<a class="btn" href="cards/">Open the cards folder</a>' if pngs else ""
    t = st["type"]
    if t.get("near_name"):
        second = (f", a hair from The {t['near_name']}: the two fitted {t['fit']:.2f} and {t['near_fit']:.2f} out of 1, "
                  "so a few more weeks of logs could tip it either way")
    else:
        second = f" with a streak of {t['secondary_name']}" if t.get("secondary_name") else ""
    how = (
        '<section class="how">'
        '<div><h3>Where this came from</h3>'
        f'<p>Read from the {esc(agents)} logs on this computer: {commas(st["prompts"])} prompts you typed in {commas(st["sessions"])} sessions, '
        f'{esc(nice_date(w["from"], True))} to {esc(nice_date(w["to"], True))}. Scripted runs (the SDK, <code>claude -p</code>, <code>codex exec</code>) '
        'are left out. Nothing was uploaded: these files exist only here.</p></div>'
        '<div><h3>How your type was picked</h3>'
        f'<p>The {esc(t["name"])}{esc(second)}. Your sessions were cut into tasks and measured by rules, the same way every time: how much the agent '
        'did per prompt, how often its work was checked, plans before edits, questions asked, turns per task and parallel agents. '
        'The type that fits those measures best wins; it describes the sessions seen, not your skill.</p></div>'
        '<div><h3>What counts</h3><ul>'
        '<li><b>Tokens</b>: output tokens your agents wrote, each reply counted once; cache reads and writes are shown apart.</li>'
        '<li><b>Lines</b>: lines added and removed by the agents\' file edits, subagents included.</li>'
        '<li><b>Clock and streaks</b>: the times of your own prompts, in this computer\'s time zone.</li>'
        '<li><b>Time with agents</b>: clock time from each prompt or agent step to the next, a gap over 15 minutes counting as a break; '
        'sessions running side by side count once. The daily figure is over the days you used an agent.</li>'
        '<li><b>Fun facts</b>: counted from your prompts on this machine; your words never leave it.</li></ul></div>'
        '<div><h3>Want a whole year next time?</h3>'
        '<p>Claude Code deletes transcripts after 30 days unless <code>cleanupPeriodDays</code> in <code>~/.claude/settings.json</code> is raised. '
        'Raise it (for example to 36500) and next year\'s Wrapped covers the full year.</p></div>'
        '</section>')
    note = "SAMPLE · MADE-UP NUMBERS" if st.get("sample") else "MADE ON THIS COMPUTER · NOTHING UPLOADED"
    body = (f'<div class="wrap"><header class="site"><img src="{logo("dark")}" alt="HirePrise">'
            f'<span class="note">{note}</span></header>'
            f'<div class="hero"><div><h1>Your Agent Wrapped ’{esc(w["to"][2:4])}</h1>'
            f'<p>You’re The {esc(t["name"])}. {esc(TAGLINES[t["key"]])} Seven cards, sized for LinkedIn (1080 × 1350). '
            'Post one, or the whole carousel.</p></div>'
            f'<div class="actions">{pdf_btn}{folder}</div></div>'
            f'<section class="post"><div class="post-head"><h2>Your caption</h2><button class="btn" type="button" data-copy="post">Copy caption</button></div>'
            f'<p>{esc(cap)}</p><span class="hint">One caption for the post: one card or the whole carousel.</span></section>'
            f'<div class="grid">{"".join(items)}</div>{evaluation_section(st.get("evaluation"))}{world_section(st)}{how}</div><div class="toast" id="toast" role="status"></div>'
            f'<script>var CAPTION={json.dumps(cap)};{JS}</script>')
    return page(f"Your Agent Wrapped ’{w['to'][2:4]}", body, CSS, fonts)
