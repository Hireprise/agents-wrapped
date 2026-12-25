# Agent Wrapped

Your year with AI coding agents, as cards you can share.

Paste this into Claude Code, Codex, Cursor, OpenCode, Gemini CLI or Antigravity CLI:

```
Make my Agent Wrapped and put it online: read https://agent-wrapped-ten.vercel.app/agent.md and follow it. No questions, just send me the link.
```

Your agent counts your year from the logs already on your machine and puts up an unlisted page of up to 12 cards: your coder type, hours with agents, lines written, your biggest day, your funniest prompt and more. It asks nothing on the way. At the end it gives you your link and tells you what it sent. Open it, sign in with Google so the cards are saved to you, and choose the name they show.

## What gets uploaded

One file, `payload.json`, about 3 to 8 KB:

- Counts, dates, and names from fixed lists (agents, models, languages, commands and tools).
- Up to three of your own short prompts for the quote card, picked by your agent. Prompts with a link, email, path, code, long number or capitalised name are never offered to it.

It never holds code, file paths, project or repo names, branch names or session ids. To check it before it goes, add "show me before you send it" to the prompt.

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

| Agent | Last 30 days, in full | The year |
|---|---|---|
| Claude Code | `~/.claude/projects/**/*.jsonl` (deleted after 30 days by default) | Prompt times from `~/.claude/history.jsonl`, and the counters in `~/.claude.json` |
| Codex | `~/.codex/sessions/**/rollout-*.jsonl` | The same files, timestamps only |
| Cursor | `state.vscdb` in Cursor's `globalStorage`, read from a copy | The same database, timestamps only |
| Gemini CLI | `~/.gemini/tmp/<project>/chats/session-*.jsonl` | `logs.json` in each project folder |
| OpenCode, versions 1 and 2 | `~/.local/share/opencode/opencode*.db`, or under `$XDG_DATA_HOME` | The same database |
| Antigravity CLI | `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript*.jsonl` | The same transcripts |

Only the terminal writes Claude Code's prompt log. If you mostly use Claude Code in VS Code, it counts for the last 30 days on the year cards, while every other agent still counts for as far back as its logs go. The page says which part of the year each agent covers.

To name your tech stack, it also reads the dependency files of the projects you worked in: `package.json`, `requirements.txt`, `go.mod` and the like. Only dependency names on a fixed list are kept, and they stay in the local report.

## The local report

Everything it writes goes under `~/.agent-wrapped/`. `out/report/report.html` is a full report that is never uploaded:

- **Compared with the world:** your lines, usage and typing beside published figures, each with its source.
- **Tech stack:** the languages, frameworks, services and tools your agents worked with.
- **AI-fluency profile:** a level, four sub-skills and eight dimensions, with what drove each score.

## How the type is read

By counting how you work, not by grading you. `references/scoring.md` has the rules. The word in front of the type, as in "The Impatient Orchestrator", is your strongest habit: the one of 15 numbers furthest past its cut-off. `scripts/agent_wrapped/contract/types.json` lists them. The scoring engine is a fork of Pairprint (MIT).
