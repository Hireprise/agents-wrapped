# Agent Wrapped

Your year with AI coding agents, Spotify-Wrapped style, made from the logs already on your computer.

It reads your local Claude Code, Codex, Gemini CLI, Antigravity CLI, Cursor and Grok Build logs and makes seven 1080×1350 cards:

1. **Your type**: Orchestrator, Architect, Pair Programmer, Reviewer, Investigator, Delegator, Vibe Coder or Shapeshifter
2. **Your model and agent**
3. **Tokens**: how many a day, and how long a person would take to type them
4. **Lines written for you**, against famous code ("more code than Apollo 11 and DOOM combined")
5. **Your time**: hours with your agents and hours a day, peak hour, longest day, streak, longest agent run
6. **Fun facts**: pleases and thank-yous (and what Sam Altman says they cost), favourite first word, your go-to skill…
7. **Summary**, with your estimated top % of Claude Code developers

Every comparison with the world names its source on the card, and `report.html` lists each source and what was estimated.

You also get each card as a PNG, a LinkedIn carousel PDF of the whole deck, one ready-to-post caption, and `report.html` to see them all.

The report also holds a private **AI-fluency profile**: a level from L1 to L5, four sub-skills, eight dimensions and your stack (languages, frameworks, databases, cloud, tools), saved in `evaluation.json`. It is never put on a card.

## Nothing leaves your computer

- The scripts make no network calls. They read the agents' logs (SQLite databases are copied before they are opened) and, to name your frameworks, the dependency lists of the projects you worked in: `package.json`, `requirements.txt`, `go.mod` and the like. Only the dependency names are read, and only names from a fixed list are kept.
- Cards never show prompt text, file paths or project names. The only words taken from your prompts are your favourite first word and your shortest prompt, each shown only when it is made of common words like "fix" or "ok".
- `payload.json` previews what a future upload to wrapped.hireprise.com will contain: numbers, plus names from fixed lists. Nothing sends it today, and anything not on a list becomes `other`.

## Run it

**In Claude Code or Codex:** clone it into your skills folder, then ask for your Agent Wrapped.

```
git clone https://github.com/Vishnurr2k01/agents-wrapped.git ~/.claude/skills/agent-wrapped   # Claude Code
git clone https://github.com/Vishnurr2k01/agents-wrapped.git ~/.codex/skills/agent-wrapped    # Codex
```

**Without an agent:** you need Python 3.9 or later. Nothing to install.

```
python agent-wrapped/scripts/wrapped.py run --open
```

Output goes to `~/agent-wrapped/<date>/`. PNGs and the PDF need Chrome, Edge, Brave or Chromium; set `AGENT_WRAPPED_BROWSER` if yours is somewhere unusual.

| Option | |
|---|---|
| `--days N` | window, default 365 |
| `--project TEXT` | only sessions whose folder contains TEXT |
| `--skip codex,cursor` | leave agents out |
| `--claude-dir`, `--codex-dir`, `--gemini-dir`, `--antigravity-dir` | logs in a non-default place |
| `--out DIR`, `--no-render`, `--open` | where to write, skip the PNGs and PDF, open the report |

| `--hide-skill` | keep your go-to skill's name off the fun card |

**Sharper profile (optional):** `wrapped.py sharpen` writes up to 300 of your typed turns into `label/batches/` for a model to label by `references/labelling.md`. Then `wrapped.py status` shows what's missing and `wrapped.py score` rebuilds everything with the labels. `work/` and `label/` hold copies of your prompts; delete them when you're done.

`wrapped.py demo` renders every type with made-up numbers. Every demo card carries a "Sample" tag at the top and "Made-up numbers" at the bottom, and the demo report says so, so a demo deck can show the design but never pass for someone's real Wrapped. `wrapped.py selftest` checks the readers and the privacy rules.

## How much history it sees

| Agent | Keeps |
|---|---|
| Claude Code | 30 days by default (`cleanupPeriodDays`). Set it higher in `~/.claude/settings.json` to keep next year's history. |
| Codex, Cursor | everything until you delete it |
| Gemini CLI | 30 days by default (`general.sessionRetention`) |
| Antigravity CLI | every conversation since 1.5.15 |

Every card says the window it covers. How each number is counted: [references/cards.md](references/cards.md). Log formats and what each agent doesn't record: [references/sources.md](references/sources.md).

## Credits

- The type comes from the pattern scoring in Pairprint (`scripts/pp_*.py`).
- The fonts are BDO Grotesk and Geist Mono, under the SIL Open Font License; their licences are in `assets/fonts/`.
- The code is MIT-licensed; see [LICENSE](LICENSE).
