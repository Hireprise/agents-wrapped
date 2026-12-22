---
name: agent-wrapped
description: Make someone's Agent Wrapped, a Spotify-Wrapped-style recap of how they work with AI coding agents, built from the agent logs already on their computer. It gives their AI-coder type (Orchestrator, Architect, Pair Programmer, Reviewer, Investigator, Delegator, Vibe Coder or Shapeshifter), top model and agent, tokens, lines written, hours spent with agents, their coding clock and fun facts, as 7 shareable 1080×1350 cards (PNGs plus a LinkedIn carousel PDF) and a local HTML report with a ready-to-post caption. It reads Claude Code, Codex, Gemini CLI, Antigravity CLI, Cursor and Grok Build logs, and nothing is uploaded. Use it whenever someone asks for their Agent Wrapped, AI Wrapped, coding wrapped or year-in-review with AI, "what kind of AI coder am I", stats or fun facts about their Claude Code / Codex / Cursor / Gemini usage, or cards or a post about their AI coding for LinkedIn, even if they never say "wrapped".
---

# Agent Wrapped

A script reads the person's local agent logs, counts everything, picks their type and draws seven cards. Your job is to run it, tell them what came out in a few lines, and help them share it. The numbers come from the script; don't add facts of your own from reading their transcripts, because the cards have to match what the script counted.

**Privacy.** Everything stays on this computer. The script makes no network calls and writes only under its output folder (default `~/agent-wrapped/<date>/`). Besides the agent logs it reads only the dependency lists (`package.json`, `requirements.txt`, `go.mod` and the like) of the projects the person worked in, to name their frameworks. The cards never show prompt text, file paths or project names. The only word taken from prompts is the favourite first word, printed only when it is a common word like "fix" or "why". `payload.json` is a preview of what a future upload to wrapped.hireprise.com would hold (numbers and names from fixed lists). Nothing uploads it yet, so if the person asks for a link or an online profile, say it is coming and that the cards and PDF are ready to post today.

Each run also scores an **AI-fluency profile** (a level from L1 to L5, four sub-skills, eight dimensions, and their stack: top languages, frameworks, databases, cloud and tools) and saves it as numbers and names from fixed lists in `evaluation.json` and in `payload.json`'s `evaluation` section, marked private. It appears only in the report's "Your AI-fluency profile" section, never on a card. It is meant for the person's HirePrise profile later, where they choose who sees it.

Below, `AW` stands for `python <this skill's folder>/scripts/wrapped.py`. It needs Python 3.9+ and nothing else; try `python3` or `py` if `python` isn't found.

## 1. Run it

```
AW run
```

- It takes a few seconds for light use and about a minute for several GB of logs; tell the person it's reading their logs before you start.
- It finds every supported agent by itself. Options are only for unusual setups: `--days N` (window, default 365), `--project TEXT` (only sessions whose folder contains TEXT), `--skip codex,cursor` (leave agents out), `--claude-dir` / `--codex-dir` / `--gemini-dir` / `--antigravity-dir` (logs in a non-default place), `--out DIR`, `--no-render` (skip PNGs and PDF).
- It prints one JSON object. Use `headline` for what you tell the person, and `report_html`, `cards_dir` and `carousel_pdf` for where things are. `warnings` and `render_note` are things to pass on. `evaluation` summarises the private fluency profile.
- On `error` with no logs found, ask which agent they use and where its logs live, then pass the matching `--*-dir`. See `references/sources.md` for each agent's default paths.

## 2. Tell them what came out

Keep it short and fun, like the first slide of a Wrapped. For example:

> You're **The Orchestrator**: you don't code with an agent, you run a team of them (217 subagents).
> Claude Code all the way, Opus 5.5 wrote 99% of its replies. 64.8M tokens and 204K lines since 24 Oct, peak hour 11 AM, a 19-day streak.
> Your 7 cards, the carousel PDF and a caption are in `~/agent-wrapped/2026-12-21/`. Want me to open the report?

- Say which window the numbers cover (`headline.window`). Claude Code deletes transcripts after 30 days by default, so for most Claude Code users the cards cover about a month, not a year.
- If `headline.world` has a top % or a famous-code line, lead with it: it is the part people share. Say "estimated" with any top %.
- If `headline.near` is set, the type was a close call ("a hair from" that type) and can flip on a later run. Say so plainly; the honest way to move it is to change how they work, never to edit the logs.
- If the type's fit is low (under 0.6) or there were fewer than 10 sessions, say the type is a rough read.
- The type describes a working style. It is not a grade, so never present it as good or bad.
- If `headline.top_skill.on_card` is true and `well_known` is false, its name is one of their own or a little-known skill. Tell them the fun card shows "Runs of <name>", and if they would rather keep the name private, run again with `--hide-skill`.
- Mention the fluency level in one line (`evaluation.level_name`) and that it is private and only in the report. Don't read out the dimension scores unless they ask.
- If they say yes, open `report_html` in their browser. It shows the post caption with a Copy button, every card with a Download PNG button, then the private profile.

## 3. Help them share it (only if they want to)

- **One card:** post the PNG as an image post and paste the caption from the report (also in `caption.txt`, and `caption` in the result). There is one caption for the whole post, whichever cards go in it. LinkedIn hides link previews on image posts, so the caption carries the link.
- **All seven:** upload `agent-wrapped-carousel.pdf` as a LinkedIn document post. It shows up as a swipeable carousel.
- They can edit the caption freely. Don't add their prompt text, project names or employer details to a caption unless they ask you to.

## 4. Offer to keep more history (Claude Code users, only with a yes)

When the run warns that Claude Code keeps transcripts for about 30 days, offer this once, after the results:

> Claude Code deletes transcripts after 30 days, so next year's Wrapped would only see the last month. I can set `cleanupPeriodDays` in `~/.claude/settings.json` so they're kept (they take disk space: your logs are about X GB now). Want that?

On a yes, read `~/.claude/settings.json` first and add `"cleanupPeriodDays": 36500` to the existing settings, keeping everything else exactly as it was. Never replace the file. On a no, leave it.

## 5. Sharpen the fluency profile (optional, only with a yes)

By default the profile is scored by rules alone, which read intent poorly. Sharpen has you label a sample of their typed turns (up to 300) so the profile is firmer; the cards stay the same apart from small shifts in the type. Offer it once, after the results, when they care about the profile:

> Your fluency profile is scored by rules alone right now. I can sharpen it by labelling up to 300 of your prompts myself, which takes a few minutes. Those prompts go to the model running this chat, as your prompts already do. Want that?

On a yes:

1. `AW sharpen` (same options as `run`, plus `--max-label-turns N`, default 300). It rewrites everything like `run`, then saves the scan in `work/` and writes label batches. Its `sharpen` block gives `label_batches`, `label_output_dir` and `labelling_guide`. If you passed `--out`, pass the same `--out` to `status` and `score`.
2. Read `references/labelling.md` first. It defines the turn types, the checks and the output format, plus the fairness rules: never judge grammar, English level or language mixing. Each batch file gets an output file with the same name in `label_output_dir`.
   - **If you can start subagents**, label the batches in parallel, one subagent per batch, at most about 6 at a time, all started in the same turn, each with this brief: "Label the turns in `<batch path>` by following `<labelling_guide>` exactly. Write only the JSON it specifies to `<label_output_dir>/<same file name>`. Don't run other tools or open the person's files. Reply with just the number of turns labelled."
   - **Otherwise** label them yourself, one batch at a time. Don't paste turn text into your replies.
3. `AW status`: `missing` lists the batches still unlabelled and `problems` lists invalid labels; fix those in the output files.
4. `AW score` rebuilds the cards, report, payload and `evaluation.json` from the saved scan with the labels (`evaluation.method` becomes `labelled`). Tell them the new level in one line.
5. `work/` and `label/` hold copies of their prompt text. Say so, and that they can delete both folders once they're happy; nothing else needs them.

## When they ask how something was counted

Read `references/cards.md`. It says, card by card, what each number counts, which logs it comes from, what is left out (temp files, copied transcripts, scripted runs) and how the type and badges are chosen. `references/sources.md` covers each agent's log format and what it doesn't record. For example, Cursor keeps no token counts and Antigravity names no model, so those cards fall back to prompts and agents.

## Other commands

- `AW run --hide-skill` keeps the go-to skill's name off the fun card and out of the payload (`score` takes it too).
- `AW demo` renders every type's deck with made-up numbers, which is handy for showing what the cards look like before running on real logs. Each demo card is marked "Sample" and "Made-up numbers"; never remove the marks or present a demo deck as the person's own.
- `AW selftest` checks the readers and the privacy rules on made-up logs. Run it if numbers look wrong after an agent update.
- No PNGs or PDF (`render_note`): no Chromium browser was found. Set `AGENT_WRAPPED_BROWSER` to Chrome, Edge, Brave or Chromium, or have them screenshot the cards from the report.
