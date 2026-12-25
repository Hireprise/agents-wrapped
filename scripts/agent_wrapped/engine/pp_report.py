"""Render the scorecard as a self-contained HTML page and a markdown summary."""
from __future__ import annotations

import html

from .pp_common import DIM_CODE, DIM_LABEL, DIMENSIONS, SUBSKILLS
from .pp_profile import ARCH_BLURB, ARCH_LABEL, LEVEL_NAMES
from ..world import SOURCES

E = html.escape
LEVEL_TEXT = {1: "The AI drives; the person accepts or re-asks.", 2: "Gives basic context and checks some results.",
              3: "Names the target and what done means, checks most changes, corrects with specifics.",
              4: "Plans larger work, keeps checkpoints matched to risk, diagnoses failures.",
              5: "Level 4 habits plus durable setup that makes parallel agents safe, and owns the result."}
SUB_TEXT = {"framing": "Sets the work up: target, constraints, what done means, a plan for big work.",
            "verification": "Checks what came back and recovers well when it fails.",
            "judgement": "Keeps control in proportion to risk, steers with specifics, builds tooling around the agent.",
            "ownership": "Understands and takes charge of what the agent wrote."}
DIM_TEXT = {
    "context": "What the first message (and anything before the first AI edit) gave the agent: the target, a constraint, what done looks like, evidence, material to read.",
    "planning": "Whether larger work was planned before the agent edited, and split into steps with a check between them.",
    "delegation": "How much AI-changed code piled up between two human checkpoints, and whether risky actions were covered.",
    "steering": "Whether follow-ups pointed at a specific line, error, behaviour or diff, rather than generic retries.",
    "verification": "Share of AI edit batches covered by a check the person owned: tests they asked for, ran or approved, or a review.",
    "recovery": "When something failed and stayed failed past a human turn: diagnosed or looped, fixed or abandoned, check intact or weakened.",
    "orchestration": "Durable setup: instruction files kept up, reusable commands or skills, hooks as gates, parallel agents that were checked.",
    "ownership": "On tasks where the agent wrote core logic: did the person ask how it works, change it, or at least test it.",
}
CHECK_NAMES = {"names_target": "named the target", "states_constraint": "stated a constraint (or a repo instruction file did)", "states_done": "said what done looks like",
               "gives_evidence": "gave evidence (error, log, screenshot)", "points_to_material": "pointed to a spec, issue or plan"}
MEASURE_TEXT = {"A": ("Autonomy", "How much the agent does per human turn: tool calls, changed lines, and the share of tool calls decided by settings."),
                "O": ("Oversight", "Share of AI edit batches covered by a human check."),
                "P": ("Planning", "Share of medium and large tasks with a plan before the first edit."),
                "Q_turns": ("Questions", "Share of human turns that ask how or why."),
                "Q_tasks": ("Question tasks", "Share of tasks where the person asked something and nothing was edited."),
                "T": ("Turns", "Median human turns per small-or-larger task."),
                "X": ("Orchestration", "Orchestration points, 0 to 4."),
                "RO": ("Hands-on", "Rejections plus the person's own edits, per edit batch.")}


def _pct(x):
    return "—" if x is None else f"{round(100 * x)}%"


def _num(x, nd=2):
    if x is None:
        return "—"
    return f"{x:.{nd}f}" if isinstance(x, float) else str(x)


def _world(rows):
    """Each comparison with its source; empty when the window is too small to compare."""
    items = "".join(f'<li><h3>{E(r["claim"])}</h3><p>{E(r["how"])}</p><p class="small mute">{E(SOURCES[r["source"]][1])} '
                    f'<a href="{E(SOURCES[r["source"]][2])}" target="_blank" rel="noopener">{E(SOURCES[r["source"]][0])}</a></p></li>' for r in rows)
    return items or '<li><p>Not enough in this window to compare yet.</p></li>'


def _share(x):
    return f'{round(100 * x["share"])}%' if x["share"] >= 0.01 else "under 1%"


def _stack(st):
    def rows(items, val, none):
        return "".join(f'<li><span>{E(x["name"])}</span><b>{val(x)}</b></li>' for x in items) or f'<li class="mute">{none}</li>'

    return (f'<div><h3>Languages</h3><p class="small mute">Share of the lines your agents wrote</p><ul>{rows(st["languages"], _share, "No code edits seen.")}</ul></div>'
            f'<div><h3>Frameworks and services</h3><p class="small mute">Share of your {"agents’ edits" if st["share_basis"] == "edits" else "prompts"} in projects that use them</p>'
            f'<ul>{rows(st["technologies"], _share, "None found: the project folders are gone, or list no dependencies.")}</ul></div>'
            f'<div><h3>Tools</h3><p class="small mute">Times your agents ran them</p><ul>{rows(st["tools"], lambda x: format(x["runs"], ","), "No commands seen.")}</ul></div>')


def _bar(score):
    if score is None:
        return '<div class="bar na"><span>not enough evidence</span></div>'
    return (f'<div class="bar" role="img" aria-label="{score} out of 100"><i style="width:{score}%"></i>'
            '<b style="left:35%"></b><b style="left:55%"></b><b style="left:75%"></b></div>')


def _hist(dist):
    if not dist or not sum(dist):
        return ""
    mx = max(dist)
    cells = "".join(f'<div><i style="height:{round(100 * n / mx)}%"></i><span>{k}</span></div>' for k, n in enumerate(dist))
    return f'<div class="hist" aria-label="tasks at each score 0 to 4: {", ".join(map(str, dist))}">{cells}</div>'


def _driver_lines(dim, dr, card):
    lines = []
    if dim == "context":
        for k in ("names_target", "states_constraint", "states_done", "gives_evidence", "points_to_material"):
            if dr.get(k) is not None:
                lines.append(f"{CHECK_NAMES[k].capitalize()}: {_pct(dr[k])} of small-or-larger tasks")
        if dr.get("big_full_marks") is not None:
            lines.append(f"Full marks on medium and large tasks: {_pct(dr['big_full_marks'])}")
    elif dim == "planning" and dr:
        lines.append(f"Plan before the first edit: {_pct(dr.get('planned'))} of medium and large tasks")
    elif dim == "delegation" and dr:
        lines.append(f"Typical largest unreviewed stretch: {_num(dr.get('median_span'), 0)} lines")
        lines.append(f"Tasks over their allowed span: {_pct(dr.get('over_allowed'))}")
        for x in dr.get("examples") or []:
            lines.append(f"e.g. {x}")
    elif dim == "steering" and dr:
        lines.append(f"Specific follow-ups: {_pct(dr.get('specific_share'))} of {dr.get('followups', 0)}")
    elif dim == "verification" and dr:
        lines.append(f"Edit batches covered by a check you owned: {_pct(dr.get('batches_covered'))} on average")
        lines.append(f"Final batch checked: {_pct(dr.get('last_batch_checked'))} of tasks")
        lines.append(f"A run you started, asked for or approved: {_pct(dr.get('person_started_run'))} of tasks")
        kinds = dr.get("check_kinds") or {}
        if kinds:
            lines.append("Checks seen: " + ", ".join(f"{k} ({n})" for k, n in list(kinds.items())[:5]))
    elif dim == "recovery" and dr:
        lines.append(f"{dr.get('episodes', 0)} failure episodes: {dr.get('fixed', 0)} fixed, {dr.get('abandoned', 0)} abandoned")
        lines.append(f"Diagnosed by you: {dr.get('diagnosed', 0)}; loops of two or more bare retries: {dr.get('loops_2_plus', 0)}")
        if dr.get("weakened_accepted"):
            lines.append(f"Weakened check accepted: {dr['weakened_accepted']}")
    elif dim == "orchestration" and dr:
        f = dr.get("flags") or {}
        lines.append(("✓ " if f.get("instructions") else "✗ ") + f"Instruction files edited in the window ({dr.get('instruction_edits', 0)} edits)")
        lines.append(("✓ " if f.get("workflows") else "✗ ") + f"Reusable commands or skills used ({dr.get('workflow_uses', 0)} uses)")
        lines.append(("✓ " if f.get("gates") else "✗ ") + f"Hooks acting as gates ({dr.get('hook_sessions', 0)} sessions)")
        lines.append(("✓ " if f.get("parallel") else "✗ ") + f"Parallel agents or sessions ({dr.get('parallel_days', 0)} days)")
        pv = dr.get("parallel_tasks_verification")
        if f.get("parallel"):
            lines.append(f"Verification on tasks with parallel work: {pv if pv is not None else 'none rated'} of 4 on average; "
                         "a 3 or a 4 here needs at least 3, else the rating stops at 2")
    elif dim == "ownership" and dr:
        tot = sum(v for v in dr.values() if isinstance(v, int)) or 1
        for k, n in sorted(dr.items(), key=lambda kv: -kv[1] if isinstance(kv[1], int) else 0):
            if isinstance(n, int):
                lines.append(f"{k.capitalize()}: {round(100 * n / tot)}% of rated tasks")
    return lines


CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#0b0b0f);--ink:light-dark(#0b0b0f,#f2f3f6);--mute:light-dark(#575763,#a4a4b0);--line:light-dark(#e3e4ea,#2a2a33);--soft:light-dark(#f5f6f8,#14141a);--blue:light-dark(#375cf5,#7b94ff);--bsoft:light-dark(#edf0fe,#131a3b);--risk:light-dark(#b93d0a,#fb923c);--rsoft:light-dark(#fff2ea,#2b1609);--ok:light-dark(#137a3d,#4ade80)}
*{box-sizing:border-box;min-width:0}html{scroll-padding-top:56px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;overflow-x:clip}
h1,h2,h3{line-height:1.1;letter-spacing:-.015em;margin:0 0 .5em;text-wrap:balance}h2{font-size:clamp(24px,3vw,32px)}h3{font-size:18px}
p{margin:0 0 1em;max-width:75ch}a{color:var(--blue)}code{font:13px ui-monospace,Menlo,Consolas,monospace}
.band{padding:clamp(28px,4vw,56px) max(5vw,16px)}.alt{background:var(--soft)}.wrap{max-width:1200px;margin:0 auto}
.mute{color:var(--mute)}.small{font-size:14px}
.top{background:#375cf5;color:#fff}.top p{color:#e8ecff}.top h1{font-size:clamp(30px,4vw,46px)}
.figs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:#6f87f7;border:1px solid #6f87f7;border-radius:12px;overflow:hidden;margin-top:22px}
.figs div{background:#375cf5;padding:14px 16px}.figs b{display:block;font-size:clamp(22px,2.6vw,30px);line-height:1.15}.figs span{font-size:14px;color:#e3e9ff}
@media(max-width:820px){.figs{grid-template-columns:repeat(2,minmax(0,1fr))}}
.tier{display:inline-block;font-size:13px;font-weight:700;padding:3px 8px;border-radius:6px;background:#fff;color:#375cf5;margin-left:6px;vertical-align:middle}
nav{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:0 max(5vw,16px)}
nav .wrap{display:flex;gap:2px;overflow-x:auto}nav a{flex:none;padding:12px 10px;font-size:14px;font-weight:500;color:var(--ink);text-decoration:none;border-bottom:2px solid transparent}nav a:hover{border-color:var(--blue)}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:clamp(20px,4vw,44px)}@media(max-width:860px){.two{grid-template-columns:minmax(0,1fr)}}
.sub{margin:0 0 16px}.sub h3{display:flex;justify-content:space-between;gap:10px;margin:0 0 4px}.sub h3 span{font-variant-numeric:tabular-nums}
.meter{height:10px;border-radius:6px;background:var(--line);overflow:hidden}.meter i{display:block;height:100%;background:var(--blue)}
.list{margin:0;padding-left:1.1em}.list li{margin-bottom:.45em}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,520px),1fr));gap:16px}
.card{border:1px solid var(--line);border-radius:12px;padding:16px 18px;background:var(--bg)}
.card header{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:6px}
.card h3{margin:0}.card .code{font-size:13px;color:var(--mute)}.big{font-size:34px;font-weight:700;line-height:1;font-variant-numeric:tabular-nums;text-align:right}
.chip{display:inline-block;font-size:12px;font-weight:700;padding:2px 7px;border-radius:5px;background:var(--bsoft);color:var(--blue);margin-top:4px}
.chip.weak,.chip.developing{background:var(--rsoft);color:var(--risk)}.chip.na{background:var(--soft);color:var(--mute)}
.bar{position:relative;height:12px;border-radius:6px;background:var(--line);margin:10px 0 4px}.bar i{position:absolute;inset:0 auto 0 0;border-radius:6px;background:var(--blue)}
.bar b{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--bg)}.bar.na{background:var(--soft);height:auto;padding:4px 8px;font-size:13px;color:var(--mute)}
.scale{display:flex;justify-content:space-between;font-size:11px;color:var(--mute)}
.hist{display:flex;gap:4px;align-items:flex-end;height:56px;margin:8px 0 2px}.hist div{flex:1;display:flex;flex-direction:column;justify-content:flex-end;height:100%;text-align:center}
.hist i{display:block;background:var(--bsoft);border-top:2px solid var(--blue);min-height:2px}.hist span{font-size:11px;color:var(--mute)}
.world{list-style:none;margin:24px 0 0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:28px clamp(20px,3vw,40px)}
.world li{border-top:2px solid var(--blue);padding-top:14px}.world h3{font-size:22px;line-height:1.2}.world p{margin:0 0 .5em}
.tech{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:clamp(20px,4vw,44px);margin-top:24px}@media(max-width:820px){.tech{grid-template-columns:minmax(0,1fr)}}
.tech h3,.tech p{margin:0}.tech ul{list-style:none;margin:10px 0 0;padding:0}.tech li{display:flex;justify-content:space-between;gap:12px;padding:7px 0;border-bottom:1px solid var(--line)}
.tech b{font-weight:500;font-variant-numeric:tabular-nums;color:var(--mute);white-space:nowrap}
.quote{font-size:14px;color:var(--mute);margin:8px 0 0;font-style:italic}
.ladder{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:16px 0}
.ladder div{border:1px solid var(--line);border-radius:10px;padding:12px;background:var(--bg)}.ladder div.on{border:2px solid var(--blue);background:var(--bsoft)}
.ladder b{font-size:24px}.ladder p{font-size:13px;margin:4px 0 0}@media(max-width:820px){.ladder{grid-template-columns:minmax(0,1fr)}}
.stack{display:flex;height:22px;border-radius:6px;overflow:hidden;background:var(--line);margin:8px 0}
.stack i{display:block;height:100%}.l1{background:#c7cdf9}.l2{background:#93a3f8}.l3{background:#5c79f6}.l4{background:#2747d9}
.legend{display:flex;flex-wrap:wrap;gap:12px;font-size:13px;color:var(--mute)}.legend span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;background:var(--c)}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;vertical-align:top;padding:7px 9px;border-bottom:1px solid var(--line)}th{color:var(--mute);font-weight:500;font-size:13px}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}.scroll{overflow-x:auto}
.fit{display:inline-block;height:8px;border-radius:4px;background:var(--blue);vertical-align:middle;margin-right:6px}
footer{padding:24px max(5vw,16px);font-size:13px;color:var(--mute);border-top:1px solid var(--line)}
@media print{nav{display:none}.band{padding:20px}}
"""


def render_html(card, detail, world, stack):
    w = card["window"]
    lv = card["level"]
    arch = card["archetype"]
    ad = detail["archetype"]
    dims = card["dimensions"]
    tools = ", ".join({"claude-code": "Claude Code", "codex": "Codex"}.get(t, t) for t in w["tools"]) or "no tool"
    scored = [(dims[d]["score"], d) for d in DIMENSIONS if dims[d]["score"] is not None]
    strengths = [d for _, d in sorted(scored, reverse=True)[:2]]
    lowest = [d for _, d in sorted(scored)[:2] if d not in strengths]
    lab = card["labels"]
    q = []
    q.append(f"""<header class="band top"><div class="wrap">
<h1>AI coding profile <span class="tier">Self-reported</span></h1>
<p>From {w['sessions']} {E(tools)} sessions on {w['days']} days ({E(str(w['from']))} to {E(str(w['to']))}). Built on this computer from local session logs; this report is never uploaded. Every score describes the work in the sessions seen, not the person.</p>
<div class="figs">
<div><b>{('L' + str(lv['value']) + ' ' + E(lv['name'])) if lv['value'] else '—'}</b><span>fluency level{(': ' + E(lv['basis'])) if lv['value'] else ': ' + E(lv['basis'])}</span></div>
<div><b>{E(ARCH_LABEL.get(arch['primary'], 'Mixed style'))}</b><span>{('fit ' + _num(arch['fit'])) if arch['primary'] else 'no archetype fits 0.5 or more'}{(' · then ' + E(ARCH_LABEL[arch['secondary']])) if arch.get('secondary') else ''}</span></div>
<div><b>{w['tasks']}</b><span>tasks from {w['human_turns']} prompts you typed</span></div>
<div><b>{_num(card['integrity']['confidence'])}</b><span>integrity confidence</span></div>
</div></div></header>
<nav aria-label="Sections"><div class="wrap"><a href="#summary">Summary</a><a href="#world">Compared with the world</a><a href="#stack">Tech stack</a><a href="#dimensions">Eight dimensions</a><a href="#level">Level</a><a href="#archetype">Archetype</a><a href="#data">Data and limits</a></div></nav>""")

    subs = []
    for name in SUBSKILLS:
        val = card["subskills"].get(name)
        width = 0 if val is None else round(25 * val)
        subs.append(f'<div class="sub"><h3>{E(name.capitalize())}<span>{"—" if val is None else f"{val:.1f} / 4"}</span></h3>'
                    f'<div class="meter"><i style="width:{width}%"></i></div><p class="small mute" style="margin:6px 0 0">{E(SUB_TEXT[name])}</p></div>')
    strong = "".join(f"<li><b>{E(DIM_LABEL[d])}</b> {dims[d]['score']} ({E(dims[d]['level'])})</li>" for d in strengths)
    low = "".join(f"<li><b>{E(DIM_LABEL[d])}</b> {dims[d]['score']} ({E(dims[d]['level'])})</li>" for d in lowest)
    q.append(f"""<section class="band" id="summary"><div class="wrap two">
<div><h2>Four sub-skills, on the live assessment's 0 to 4 scale</h2>{''.join(subs)}
<p class="small mute">Each sub-skill is the mean of its dimensions below; a dimension without enough evidence drops out. These are the same four sub-skills HirePrise's AI-allowed assessment grades, so a live test can confirm them.</p></div>
<div><h2>Highest and lowest of the eight dimensions</h2>
<h3>Highest</h3><ul class="list">{strong or '<li>Not enough evidence yet.</li>'}</ul>
<h3 style="margin-top:18px">Lowest</h3><ul class="list">{low or '<li>Not enough evidence yet.</li>'}</ul>
<p class="small mute">Scores run 0 to 100: strong from 75, solid from 55, developing from 35. Thin evidence is pulled toward the middle, so a short streak never reads as mastery.</p></div>
</div></section>""")
    q.append(f"""<section class="band alt" id="world"><div class="wrap"><h2>Compared with the world</h2>
<p>Your last 30 days beside published numbers. Every comparison names its source, and anything estimated says so.</p>
<ul class="world">{_world(world)}</ul></div></section>""")
    q.append(f"""<section class="band" id="stack"><div class="wrap"><h2>Your tech stack</h2>
<p>From your agents' edits and commands, and the dependency files of the projects you worked in.</p>
<div class="tech">{_stack(stack)}</div></div></section>""")

    cards = []
    for d in DIMENSIONS:
        x = dims[d]
        sc = x["score"]
        n = x.get("tasks", x.get("episodes", x.get("sessions", 0)))
        unit = x.get("unit", "tasks")
        conf = f"{x['confidence']} confidence" if x.get("confidence") else f"needs {x['minimum']} {unit}, saw {n}"
        drv = _driver_lines(d, detail["drivers"].get(d) or {}, card)
        quotes = [e["quote"] for e in detail.get("evidence") or [] if e["dimension"] == d][:2]
        chip_cls = "na" if sc is None else x["level"]
        cards.append(f"""<article class="card"><header><div><h3>{E(DIM_LABEL[d])}</h3><div class="code">{DIM_CODE[d]} · {n} {E(unit)} · {E(conf)}</div>
<span class="chip {E(chip_cls)}">{E(x['level'])}</span></div><div class="big">{'—' if sc is None else sc}</div></header>
<p class="small mute" style="margin:0">{E(DIM_TEXT[d])}</p>{_bar(sc)}<div class="scale"><span>0</span><span>35</span><span>55</span><span>75</span><span>100</span></div>
{_hist(x.get('distribution'))}{'<p class="small mute" style="margin:0">tasks at each 0–4 rating</p>' if x.get('distribution') and sum(x['distribution']) else ''}
<ul class="list small" style="margin-top:10px">{''.join(f'<li>{E(l)}</li>' for l in drv)}</ul>
{''.join(f'<p class="quote">“{E(qq)}”</p>' for qq in quotes)}</article>""")
    q.append(f"""<section class="band alt" id="dimensions"><div class="wrap"><h2>Eight dimensions, each rated 0 to 4 per task on fixed anchors</h2>
<p>Each task is rated on the dimensions that apply to its size, then the ratings are averaged by task size (question 1, small 1, medium 2, large 3; trivial edits don't count) with three phantom tasks at the midpoint, and scaled to 100.</p>
<div class="cards">{''.join(cards)}</div></div></section>""")

    dist = lv.get("distribution") or {}
    stack = "".join(f'<i class="l{L}" style="width:{round(100 * dist.get(L, 0), 1)}%" title="L{L}: {_pct(dist.get(L, 0))}"></i>' for L in (1, 2, 3, 4))
    ladder = "".join(f'<div class="{"on" if lv["value"] == L else ""}"><b>{L}</b> <strong>{LEVEL_NAMES[L]}</strong><p>{E(LEVEL_TEXT[L])}</p></div>' for L in (1, 2, 3, 4, 5))
    q.append(f"""<section class="band" id="level"><div class="wrap"><h2>Fluency level: what happens on most of the work, not the best day</h2>
<div class="ladder">{ladder}</div>
<div class="two"><div><h3>Task weight at each level</h3><div class="stack">{stack}</div>
<div class="legend"><span style="--c:#c7cdf9">L1 {_pct(dist.get(1, 0))}</span><span style="--c:#93a3f8">L2 {_pct(dist.get(2, 0))}</span><span style="--c:#5c79f6">L3 {_pct(dist.get(3, 0))}</span><span style="--c:#2747d9">L4 {_pct(dist.get(4, 0))}</span></div>
<p class="small" style="margin-top:12px">{E(lv['basis'])}.{(' ' + E(lv['note']).capitalize() + '.') if lv.get('note') else ''}</p></div>
<div><h3>How a task gets its level</h3><ul class="list small"><li>L1: verification below 1, or a weakened check accepted.</li><li>L2: verification and framing at 1 or more.</li><li>L3: framing, verification and judgement all at 2 or more.</li><li>L4: all at 3 or more on a medium or large task.</li><li>The profile level is the highest level that holds 60% of task weight. L5 {E(lv.get('l5') or '')}.</li></ul></div></div>
</div></section>""")

    fits = ad["fits"]
    fit_rows = "".join(f'<tr><td>{E(ARCH_LABEL[k])}</td><td><span class="fit" style="width:{round(120 * v)}px"></span>{v:.2f}</td><td class="small mute">{E(ARCH_BLURB[k])}</td></tr>'
                       for k, v in sorted(fits.items(), key=lambda kv: -kv[1]))
    m = ad["measures"]
    mrows = "".join(f"<tr><td>{E(MEASURE_TEXT[k][0])}</td><td class='n'>{_num(m.get(k))}</td><td class='small mute'>{E(MEASURE_TEXT[k][1])}</td></tr>" for k in MEASURE_TEXT)
    q.append(f"""<section class="band alt" id="archetype"><div class="wrap"><h2>Work style: {E(ARCH_LABEL.get(arch['primary'], 'Mixed style'))}</h2>
<p>{E(ARCH_BLURB.get(arch['primary'], 'No archetype fits at 0.5 or more, so the style is mixed.'))} Archetypes describe style, not quality; the eight scores carry quality.</p>
<div class="two"><div class="scroll"><table><thead><tr><th>Archetype</th><th>Fit</th><th>What it means</th></tr></thead><tbody>{fit_rows}</tbody></table></div>
<div class="scroll"><table><thead><tr><th>Measure</th><th class="n">Value</th><th>Definition</th></tr></thead><tbody>{mrows}</tbody></table></div></div></div></section>""")

    q.append(f"""<section class="band" id="data"><div class="wrap two"><div>
<h2>What was read, and what counts</h2>
<ul class="list small">
<li>{w['sessions']} interactive sessions; scripted runs (SDK, <code>claude -p</code>, <code>codex exec</code>) were dropped.</li>
<li>{w['human_turns']} prompts typed by a person. Tool results, reminders, agent notifications and subagent transcripts are never counted as the person's.</li>
<li>Tasks by size: {E(', '.join(f'{k} {v}' for k, v in sorted(w['tasks_by_size'].items())))}. Q had no edits, C0 trivial (not scored), C1 small, C2 medium, C3 large; sensitive paths move a task up one size.</li>
<li>Turn labels: {lab.get('model', 0)} turns labelled by the model in this session, {lab.get('pattern', 0)} by patterns ({_pct(lab.get('model_share_in_tasks'))} model coverage). Below half, label-based dimensions drop one confidence step.</li>
<li>Integrity confidence {_num(card['integrity']['confidence'])}{(': ' + E('; '.join(card['integrity']['reasons']))) if card['integrity']['reasons'] else ': no signals'}.</li>
<li>Publishable profile (15 sessions on 3 days, 5 dimensions scored): {'yes' if card['publishable']['ok'] else 'not yet'}.</li></ul>
</div><div>
<h2>Never scored</h2>
<ul class="list small"><li>Prompt length, grammar, spelling, politeness or which language you write in.</li><li>Tokens, cost, hours, streaks or time of day.</li><li>Permission mode or auto-approval on their own, and interrupt counts.</li><li>Anything the agent did on its own, like running tests unprompted.</li><li>Model or effort settings, and AI-text detectors.</li></ul>
<h3>Limits</h3><ul class="list small"><li>Checks you ran outside the chat are invisible here, so Verification may under-count.</li><li>Ownership tops out at 3 from logs; a 4 needs the live interview.</li><li>This is the Self-reported tier: L5 and the Captured, Corroborated and Verified tiers need live capture, matched commits or a HirePrise AI-allowed test.</li><li>Thresholds are starting values from the Pairprint spec ({E(card['spec'])}), not calibrated findings.</li></ul>
</div></div></section>
<footer>Pairprint scorer · spec {E(card['spec'])} · labels {E(card['prompt_version'])} · generated {E(card['generated'])}. scorecard.json beside this file holds only scores and counts. This page holds clipped, redacted quotes of your prompts, so share it with care.</footer>""")
    title = "AI coding profile"
    return f"<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>{title}</title><style>{CSS}</style></head><body>{''.join(q)}</body></html>\n"


def render_md(card, detail, world, stack):
    w, lv, arch, dims = card["window"], card["level"], card["archetype"], card["dimensions"]
    out = ["# AI coding profile (self-reported)", "",
           f"{w['sessions']} sessions on {w['days']} days, {w['from']} to {w['to']}; {w['tasks']} tasks from {w['human_turns']} typed prompts. Tools: {', '.join(w['tools'])}.", "",
           f"- **Level:** {('L' + str(lv['value']) + ' ' + lv['name']) if lv['value'] else 'not enough evidence'} ({lv['basis']}){(' — ' + lv['note']) if lv.get('note') else ''}",
           f"- **Archetype:** {ARCH_LABEL.get(arch['primary'], 'mixed style')}" + (f" (fit {arch['fit']:.2f}" + (f"; then {ARCH_LABEL[arch['secondary']]}" if arch.get('secondary') else "") + ")" if arch['primary'] else ""),
           "- **Sub-skills (0–4):** " + ", ".join(f"{k} {'—' if v is None else v}" for k, v in card["subskills"].items()),
           f"- **Integrity confidence:** {card['integrity']['confidence']}" + (f" ({'; '.join(card['integrity']['reasons'])})" if card['integrity']['reasons'] else ""),
           f"- **Labels:** {card['labels'].get('model', 0)} model, {card['labels'].get('pattern', 0)} pattern ({_pct(card['labels'].get('model_share_in_tasks'))} model coverage in scored tasks)",
           "", "## Compared with the world", ""]
    out += [f"- **{r['claim']}.** {r['how']} Source: {SOURCES[r['source']][0]}, {SOURCES[r['source']][2]}" for r in world] or ["Not enough in this window to compare yet."]
    out += ["", "## Tech stack", "",
            "- **Languages:** " + (", ".join(f"{x['name']} {_share(x)}" for x in stack["languages"]) or "none seen"),
            "- **Frameworks and services:** " + (", ".join(f"{x['name']} {_share(x)}" for x in stack["technologies"]) or "none found"),
            "- **Tools:** " + (", ".join(f"{x['name']} {x['runs']:,}" for x in stack["tools"]) or "none seen"),
            "", "## Eight dimensions", "", "| Dimension | Score | Level | Evidence | Confidence |", "|---|---:|---|---:|---|"]
    for d in DIMENSIONS:
        x = dims[d]
        n = x.get("tasks", x.get("episodes", x.get("sessions", 0)))
        out.append(f"| {DIM_CODE[d]} {DIM_LABEL[d]} | {'—' if x['score'] is None else x['score']} | {x['level']} | {n} {x.get('unit', 'tasks')} | {x.get('confidence') or 'below minimum ' + str(x['minimum'])} |")
    out += ["", "## What drove each score", ""]
    for d in DIMENSIONS:
        lines = _driver_lines(d, detail["drivers"].get(d) or {}, card)
        if lines:
            out.append(f"**{DIM_LABEL[d]}.** " + "; ".join(lines))
            out.append("")
    if detail.get("evidence"):
        out += ["## In your words", ""]
        for e in detail["evidence"][:10]:
            out.append(f"- {DIM_LABEL[e['dimension']]}: “{e['quote']}”")
        out.append("")
    out += ["Scores describe the work in the sessions seen, not the person. Thresholds are starting values from the Pairprint spec; checks run outside the chat are invisible, so Verification may under-count."]
    return "\n".join(out) + "\n"
