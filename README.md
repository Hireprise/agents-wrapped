# Agent Wrapped

Your year with AI coding agents, as cards you can share.

Paste this into Claude Code, Codex, Cursor, OpenCode, Gemini CLI or Antigravity CLI:

```
Make my Agent Wrapped and put it online: read https://wrapped.hireprise.com/agent.md and follow it. No questions, just send me the link.
```

Your agent counts your year from the logs already on your machine and puts up an unlisted page of up to 14 cards: your coder type, hours with agents, tokens used, lines written, your biggest day, your power hour, your funniest prompt and more. It asks nothing on the way. At the end it gives you your link and tells you what it sent. Open it, sign in with Google so the cards are saved to you, and choose the name they show.

## What gets uploaded

One file, `payload.json`, about 3 to 8 KB:

- Counts, dates, and names from fixed lists (agents, models, languages, commands and tools). The counts include how many prompts you sent on each day and at each hour, and how you prompt: how many prompts were sent while the agent was still working, have no capital letter, end in dots or start with "also", how fast you reply, how often you switch chats or pick one up again on another day, how long your longest sitting was, how many prompts went to an agent that marks pasted text and how many words you typed in them, and how many git pushes you made and how many late at night.
- A private AI-fluency score: a level and eight skill scores, worked out on your machine and never shown on your page. When you sign in, a box decides whether HirePrise emails you a profile made from it. It starts ticked.
- Up to three of your own short prompts for the quote card, picked by your agent. It is only offered prompts of up to 80 characters in which every word is on a list of ordinary words (`scripts/agent_wrapped/plain_words.py`), which leaves out the names of clients, projects and people unless a name is itself such a word. Prompts with a link, email, path, code, an amount or a number of three digits or more are left out too.

It never holds code, file paths, project or repo names, branch names or session ids, so it is made to be safe on a work laptop. If your company has rules about sharing usage counts, check them first. To check it before it goes, add "show me before you send it" to the prompt.

Only someone with the link can open your page. The link your agent gives you is your own private one, where you can pick a look, change your name, hide cards or delete the page. To share, use the Share button on the page, which gives out the public link. Your email is never shown.

## Run it yourself

You need Python 3.9 or later. There is nothing to install.

```
python scripts/wrapped.py
```

That does the whole run and leaves the quote card out, since no agent is there to pick. The steps also run on their own:

```
python scripts/wrapped.py scan                    which agents have logs here, as counts
python scripts/wrapped.py build                   count, and send nothing yet
python scripts/wrapped.py preview                 the upload in plain words
python scripts/wrapped.py quotes candidates|set --pick JSON|clear
python scripts/wrapped.py upload [--open]         put the page up; a re-run updates the same page
python scripts/wrapped.py open
python scripts/wrapped.py delete --yes
```

To keep it as a skill, clone this repo to `~/.claude/skills/agent-wrapped` (Claude Code) or `~/.codex/skills/agent-wrapped` (Codex), then ask for your Agent Wrapped.

## What it reads

Your type and how you work are read from the last 30 days. Hours, lines, tokens and the small counts cover the whole year: every conversation that is still on your machine is counted, and what Claude Code has deleted is estimated.

| Agent | Conversations | Prompt times and other counts for the year |
|---|---|---|
| Claude Code | `~/.claude/projects/**/*.jsonl` (deleted after 30 days by default) | Prompt times and small counts from `~/.claude/history.jsonl`, tokens, messages and active days from `~/.claude/stats-cache.json`, and the counters in `~/.claude.json` |
| Codex | `~/.codex/sessions/**/rollout-*.jsonl` | The same files, timestamps only |
| Cursor | `state.vscdb` in Cursor's `globalStorage`, read from a copy | The same database, timestamps only |
| Gemini CLI | `~/.gemini/tmp/<project>/chats/session-*.jsonl` | `logs.json` in each project folder |
| OpenCode, versions 1 and 2 | `~/.local/share/opencode/opencode*.db`, or under `$XDG_DATA_HOME` | The same database |
| Antigravity CLI | `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript*.jsonl` | The same transcripts |

Only the terminal writes Claude Code's prompt log. If you mostly use Claude Code in VS Code, some of your earlier prompts can't be counted, and the numbers they would change are shown as a minimum, such as "177+ active days".

### How the missing months are estimated

Claude Code deletes conversations after 30 days, and with them the hours, the lines and the small counts. So that every card covers the same months, those are filled in from two things that it keeps: the time of each prompt, and the number of messages per day in the statistics behind the Stats tab of `/usage`. They are used only when they agree with a fresh count of your last 30 days.

- The conversations still on your machine show how much time, code and tokens go with one prompt. Older prompts count for less when they set off fewer messages back then, or when the gaps between them were shorter.
- Only the missing part is estimated. What was counted stays as it is, and so do your prompts, active days, streak and longest session. Pleases, questions and the like are counted in the prompt log where it has them. That text is read on your machine and dropped; only the counts are sent.
- A "~" marks every number that is part estimate, rounded to what the estimate can carry. A "+" marks a minimum.
- With fewer than 20 prompts or 3 days of conversations to learn from, nothing is estimated and the cards say what they cover.

How close is it? On one developer's logs, we hid conversations from before the last 30 days that were still there. The hours filled in for them came within 2% of the real ones and the lines within 10%. Without the statistics to go by, both came out about a third too low, and with only 14 days to learn from, the lines came out at half. So read a "~" as a fair guess that leans low, not as a count.

Claude Code saves its statistics only when you open the Stats tab, so open it once before you make your Wrapped if you never have. The page says how many prompts are estimated for, and which part of the year each agent covers.

To name your tech stack, it also reads the dependency files of the projects you worked in: `package.json`, `requirements.txt`, `go.mod` and the like. Only dependency names on a fixed list are kept, and they stay in the local report.

## The local report

Everything it writes goes under `~/.agent-wrapped/`. `out/report/report.html` is a full report that is never uploaded, though the AI-fluency scores in it are:

- **Compared with the world:** your lines, usage and typing beside published figures, each with its source.
- **Tech stack:** the languages, frameworks, services and tools your agents worked with.
- **AI-fluency profile:** a level, four sub-skills and eight dimensions, with what drove each score.

## How the type is read

By counting how you work, not by grading you. `references/scoring.md` has the rules. The word in front of the type, as in "The Impatient Orchestrator", is your strongest habit: the one of 30 numbers furthest from a typical developer's. If none stands out, it is the hour you prompt most, as in "The 4 PM Orchestrator". `scripts/agent_wrapped/contract/types.json` lists them. The scoring engine is a fork of Pairprint (MIT).
