# How every number on the cards is counted

All counting happens in `scripts/aw_stats.py` (the person's side) and `scripts/aw_usage.py` / `scripts/aw_agents.py` (the agent's side). The same logs always give the same cards.

## Ground rules

- **Window.** The run reads the last `--days` (365 by default), but each agent keeps its own history:
  - Claude Code deletes transcripts after `cleanupPeriodDays` (30 by default).
  - Gemini CLI also keeps 30 days by default.
  - Codex and Cursor keep history until the person deletes it.

  The window shown on the cards runs from the first prompt found to the last.
- **Prompts** are what the person typed: prompts, queued prompts and slash commands. These are not prompts:
  - text the agent injected (environment context, AGENTS.md, hook output, tool results)
  - sessions run by scripts (Claude Code `sdk-*` entrypoints, `codex exec`, Codex subagents)
  - a prompt a resumed or forked session copied into its own file, which counts once
- **Copies count once.** A resumed Claude Code session copies earlier replies and tool results into its new file. Replies are matched by message id, tool calls and results by tool-use id, and Codex token records by response id.
- **Not counted as lines:** files in temp folders (`/tmp`, `AppData/Local/Temp`, scratchpads), lock files, `.min.js`, `.map`, `.svg`, `.csv`, and the agents' own folders (`~/.claude/projects`, `~/.codex`).

## 01 · Your type

Pairprint's pattern scoring sorts the person's turns into tasks and computes these measures:

| Measure | Meaning |
|---|---|
| A, autonomy | tool calls and lines per prompt, and how often settings rather than the person approved actions |
| O, checking | share of change batches followed by a test, build or check |
| P, planning | share of big tasks that started from a plan |
| Q, questions | share of turns that ask how or why |
| T, turns per task | the median number of prompts per task |
| X, orchestration | points for instruction files, reusable workflows, hooks and parallel agents |
| RO | rejections plus the person's own edits per batch |

Each type has a fit from 0 to 1: the lowest of its conditions, each scaled between a threshold and its maximum.

| Type | Conditions |
|---|---|
| Orchestrator | A ≥ .6, O ≥ .6, X ≥ 2 |
| Architect | P ≥ .6, context score ≥ 75, T ≤ 4 |
| Reviewer | O ≥ .75, A ≤ .6, RO ≥ .25 |
| Investigator | Q ≥ .3 of turns, or ≥ .4 of tasks |
| Pair Programmer | T ≥ 6, A from .3 to .6, steering ≥ 55 |
| Delegator | A ≥ .6, T ≤ 3, O from .35 to .6 |
| Vibe Coder (Pairprint's private "Autopilot") | A ≥ .6, O on big tasks ≤ .35, and an accepted weak change or a fix loop |

The best fit at or above 0.5 wins. On a tie, any other type beats Vibe Coder. A second fit at or above 0.5 is the secondary type. With no fit at 0.5, the type is **Shapeshifter**. When the runner-up is within 0.05 of the winner (and at 0.4 or more), it is the near type: card 01 says "A hair from The <near type>." in place of the second badge, the caption says it too, and the report gives both fits. A near call can flip between runs as new logs come in, so the card says so rather than hiding it. The pill on the card gives the evidence for the type, such as the subagent count for an Orchestrator or planned tasks for an Architect.

**Badges**, two of which go on the type card:
- Night Owl: 25% or more of prompts between 22:00 and 04:59.
- Early Bird: 20% or more between 05:00 and 08:59.
- Weekend Warrior: 25% or more on weekends.
- Streak Master: active 10 or more days in a row.
- Multi-Agent: a second agent with 5% or more of prompts.
- Polyglot: 5 or more programming languages with 20 or more lines each.
- Speedrunner: median prompt of 12 words or fewer.
- Marathoner: 4 hours or more of time with agents without a break (see 05).

## 02 · Your model

- **Model:** the share of the agents' replies each model wrote. Claude Code counts one reply per message id, so a reply split across several lines counts once. Codex counts one per token record, and Gemini one per message.
- **Your agent:** the agent with the most prompts, and its share when there is more than one.
- **Where:** the surface its sessions ran in, such as Terminal, VS Code, Desktop app, Cursor app or Grok Build app.
- When no agent names its model (Antigravity alone), the card splits by agent instead.

## 03 · Tokens

- **Output tokens** are what the agents wrote. Codex and Gemini count reasoning ("thinking") tokens as output.
- Cache reads and cache writes are shown apart, because they dwarf everything else and mean little.
- **A day** is output tokens divided by active days.
- **Typing:** how long a person typing at 52 words a minute (the average of 168,000 typists, Dhakal et al. 2018) would need, at 2,080 working hours a year. Tokens become words at 0.58 a token for Claude models and 0.75 for others, the low end, so the time is never inflated.
- Under 40 hours of typing, the card says how many copies of *War and Peace* (about 780K tokens), *The Great Gatsby* (about 62K) or novel pages it is instead.
- **Top % (on the summary card):** shown only when Claude Code is the top agent. Its tokens are priced at today's API list prices per model (input, output, cache read, cache write) and divided by Claude Code's active days. That is placed on a log-normal through Anthropic's published average ($13 a developer per active day) and 90th percentile ($30), then rounded up to a step (1, 2, 3, 5, 10, 15, 20, 25%). It is labelled "Estimated" and appears only for the top 25%. Dollars never appear on a card, only in the report: a subscription costs less, so it measures usage, not a bill.
- When no agent logs tokens (Cursor alone), the card shows prompts instead.

## 04 · Lines written for you

- **Claude Code:** `+` and `-` lines from each edit's patch, and every line of a newly created file.
- **Codex:** `+` and `-` lines from `apply_patch`.
- **Gemini CLI and Antigravity:** a line diff of each replacement's old and new text, and every line of a written file. A cancelled or failed edit counts nothing.
- The languages come from file extensions. Markdown and JSON are listed, but the top language is the top *programming* language.
- **Famous code:** the biggest released codebase, or pair of them, that the lines added beat: MS-DOS 1.25 (13,580 lines), Wolfenstein 3D (42,178), MS-DOS 2.0 (51,686), DOOM (54,640), Quake (119,308), Apollo 11's guidance computer (130,186), Quake III Arena (332,692) and MS-DOS 4.0 (495,680), every line of every source file counted from their public repos. One codebase wins over a pair when it is at least 90% as big. "Twice over" and "N times over" are rounded down. Under 13,580 lines it says what share of MS-DOS 1.25 they wrote.
- Under 13,580 lines the card lists the top languages instead.
- **Team (report only):** lines added per week (over the window, at least a week) against the median developer's 712 a week in Cursor's Developer Habits report (May 2026), at 3× or more, with a top % from a log-normal through that median and the mean (8.6K).

## 05 · Your time

- **Time with agents** is the headline: clock time from each of your prompts and each agent step to the next, any gap over 15 minutes counting as a break (WakaTime's default). Sessions running side by side count once. The daily figure divides it by the days with a prompt. Times are rounded down. With under an hour in total, the peak hour is the headline instead.
- **Longest day** is the day with the most time with agents; it replaces the busiest day when the time headline shows.
- Hours and days use this computer's local time zone.
- The peak hour is the hour with the most prompts.
- "After midnight" covers 00:00 to 04:59.
- The streak is the longest run of consecutive days with at least one prompt.
- The busiest day is the day with the most prompts.
- **Longest agent run** (Claude Code only): each prompt is timed from when it was sent to the agent's last step before the next prompt, and a pause over 30 minutes ends it. Shown as the third stat when it is over 45 minutes (Anthropic's 99.9th percentile for interactive Claude Code); otherwise the third stat is the busiest day's prompts. Total agent hours and the median turn are in the report.

## 06 · Fun facts

The please and thank-you tile is always first and runs full width, beside Sam Altman's line that pleases and thank-yous cost OpenAI "tens of millions of dollars". Two more tiles follow, chosen in this order from the facts that apply (nothing else is on the card):
1. Favourite first word: 5 or more prompts, common words only.
2. Please and thank-yous: always shown, even at zero ("Straight to business"). "Please" is please, pls or plz; thank-yous count thanks, thank you, thx, ty, tysm, cheers and similar, at most once per prompt.
3. Go-to skill: the skill run most often, 3 or more runs, and how many different skills were used. It counts the agent's Skill tool calls and skills typed as slash commands; the agents' own commands (`/compact`, `/model`, Gemini's `/stats` and so on) are not skills. A plugin prefix is dropped (`anthropic-skills:skill-creator` is `skill-creator`). `--hide-skill` keeps the name off the card.
4. "No, not that": interrupts plus rejected tool calls, 3 or more.
5. Docs before code: Markdown edits at least equal to the top language's edits.
6. Subagents: 5 or more.
7. Approved plans: 2 or more.
8. `/clear`s: 5 or more.
9. Shell commands and the favourite one: 20 or more.
10. Prompts that ask a question: 10 or more.
11. Projects: 3 or more.


## 07 · Summary

This card repeats six headline numbers (top agent, top model, tokens, lines, time with agents, top language; the peak hour when the time is under an hour), under the Top % badge when there is one. Its footer gives:
- the window
- the agents whose logs were read
- Claude Code's lifetime counters from `~/.claude.json`, if present: first use, launches and projects ever opened. These cover the whole install, not just the transcript window.

## The private AI-fluency profile (report only, never on a card)

The same engine that picks the type also scores the sessions on eight dimensions (context, planning, delegation, steering, verification, recovery from AI errors, orchestration, ownership; each 0–100 with a confidence), four sub-skills (0–4) and a level from L1 Reactive to L5 Leading. A level needs at least 5 small-or-larger tasks. By default turns are read by rules (`evaluation.method` is `patterns`). After Sharpen, the turns the model labelled replace the rule reading (`labelled`), and `labels.model_share_in_tasks` says what share that was.

It also holds the person's **stack**:
- Languages: share of the code lines the agents wrote, by file extension.
- Technologies (frameworks, libraries, databases, cloud, testing, infra): read from the dependency files and config files of each project folder that still exists, down to three levels and skipping `node_modules`, build and virtual-env folders. Only dependency names are read, and only names in `scripts/aw_stack.py`'s tables come out, so a private package or repo name never does. A technology's share is the share of the agents' file edits made under a folder whose dependency file names it: a backend edit counts for FastAPI, not for the frontend's Next.js. With no edits logged (Cursor, Grok Build), it is the share of prompts typed in projects that use it (`share_basis`). `top` picks the leading language and the leading framework of each kind.
- Tools: the first word of the commands the agents ran, from a fixed list (git, npm, docker, kubectl, az, pytest...).

The home folder, drive roots and temp or agent-internal folders are never read as projects.

`evaluation.json` holds the profile as numbers and names from fixed lists only: no quotes, project names or per-project breakdown. It is also `payload.json`'s `evaluation` section, marked `"visibility": "private"`, for the person's HirePrise profile.

## payload.json (the future upload)

- It holds numbers, enums and names from fixed lists.
- Models, surfaces, languages and opener words outside those lists become `other`; a skill not on the public list becomes `custom`.
- It holds no prompt text, paths, project names or shortest prompt.
- Its `evaluation` section is the private fluency profile above.
- Nothing sends it yet. It previews contract `agent-wrapped.v1`.
