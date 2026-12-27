---
name: agent-wrapped
description: Agent Wrapped, a Spotify-Wrapped-style recap of a developer's year with AI coding agents (Claude Code, Codex, Cursor, OpenCode, Gemini CLI, Antigravity CLI), counted from the logs on this machine and put online as an unlisted page of shareable cards. Use it when someone asks for their Agent Wrapped, their AI coding wrapped or year in review, "my year with Claude Code", which type of AI coder they are as cards, or runs /agent-wrapped.
---

# Agent Wrapped

Agent Wrapped reads the developer's agent logs on this machine, counts their year, and puts up a page of up to 14 cards that they can share on LinkedIn. Python scripts do all the counting, so every number is counted, never written by a model, and the same logs always give the same numbers.

**Assume this is a work laptop.** Prompts, code, file names, and project or client names stay on this computer. `AW upload` is the only command that may send anything, and it sends only `payload.json`, whose only free text is up to three short, harmless prompts. Never send, paste or summarise anything else from the logs, in any tool or in your reply, and never run `claude -p "/usage"`: what it prints includes file paths and skill names. If the person isn't sure their company allows sharing usage counts, stop after the build and let them decide.

**Asking for a Wrapped is asking for the page, so do the whole run without questions and report once, at the end.** The page is unlisted: only someone with its link can open it, and the developer can hide any card or delete it.

**What leaves the machine.** Only `payload.json`: counts (how many prompts on each day and at each hour among them, and small habits such as prompts without a capital letter, the usual time to reply and git pushes late at night), dates, names from fixed allowlists (agents, models, languages, commands, tools, a few common first words), a private AI-fluency score (a level and eight skill scores, never shown on the page), and up to three of the developer's short prompts for the quote card, word for word. It never holds code, file paths, project or repo names, branch names or session ids. Nothing else makes a network call. To name the tech stack in the local report, it also reads the dependency files of the projects they worked in (`package.json`, `requirements.txt`, `go.mod` and the like); none of that is uploaded.

Below, `AW` stands for `python "<this skill's folder>/scripts/wrapped.py"` (Python 3.9+, standard library only). Use `python3` if `python` isn't found, or `py` on Windows. Every command prints JSON.

## 1. Build

```bash
AW build
```

This reads every agent's logs it finds, and can take a few minutes on a big history. Add `--agents claude-code,codex` only if the developer named the agents they want, and `--name "<name>"` only if they gave a name for the page. Never take a name from git, the computer or an account: the page asks for one.

If it returns an `error`, no logs were found: say Agent Wrapped looks in `~/.claude`, `~/.codex`, Cursor's `state.vscdb`, OpenCode's `~/.local/share/opencode` and `~/.gemini`, and stop. If `problems` is not empty, the build can't be sent: say so, and stop.

## 2. Pick the quotes

`quote_candidates` in the build's answer are the developer's own prompts that read funny, frustrated, wholesome or late at night. Pick the funniest one to three yourself:

```bash
AW quotes set --pick '[{"id":3},{"id":7,"text":"the same words, some cut"}]'
```

Candidates are short and use only ordinary words, but they still go on a page other people may see, so a candidate has to be harmless to a stranger and to the person's employer. Leave out any that names or describes a person, a company, a client or an unreleased project, says anything about health, money, love, politics or religion, insults someone, or that you have any doubt about. You can shorten one by cutting words, never by adding or changing them. If none are both funny and harmless, skip this step: the page simply has no quote card.

If `quotes` in the build's answer already lists some, they were picked on an earlier run. Keep them and skip this step.

## 3. Upload

```bash
AW upload --open
```

This puts up the page, or updates it if this machine already made one, and opens it in the browser. If it fails with `rate_limited`, give the wait time. For any other error, show the message and stop.

## 4. Report back

Keep it short:

- Their link: `owner_url`, whole, with everything after the `#`. It is open in their browser already. It starts with a Google sign-in, which saves the cards to them so they aren't lost, then asks what name to show on the cards.
- That link can edit or delete the page, so it is only for them. To share, they use the Share button on the page.
- What was sent: the counts, the private AI-fluency score, which never shows on the page, plus the `quotes` in the upload's answer, word for word, or that no prompts were sent. They can read all of it in the `preview` file.
- Their title, such as "The Impatient Orchestrator". Use the `title` in the upload's answer, since that one is on the page; if it has none, give the build's `title`. When the title is the same as the build's, add the build's `title_line`, word for word, unless it is null.
- The most surprising of the build's `facts`. Facts are counted on this machine and are not in the upload; of them, the page can show only the quiet hours.
- The `notes` from the build that matter to them, in a sentence or two: which part of the year each agent counts for, and what the logs no longer held.

**Never pass an estimate off as a count, or 30 days off as a year.** Claude Code deletes conversations after 30 days unless told not to.

- When `notes` says that numbers with a ~ include an estimate, the page fills in the missing months. Say "about" with the hours, lines, files and tokens you mention, and that part of them is estimated.
- When `notes` says instead that counts are from the last 30 days, say so beside any hours, lines or small count you mention. Tokens and active days can reach further back, through Claude Code's saved statistics and prompt log; give the date they start from.
- Their type and how they work are always read from the last 30 days.

Don't quote other prompts, `report.html` or the label batches in the chat, and don't offer the extras below.

## Only when they ask

- **"Update my Wrapped":** the same steps; the same page updates.
- **"Change my quote" or "remove it":** `AW quotes candidates` and `AW quotes set`, or `AW quotes clear`. Then `AW upload`.
- **"Show me before you send it":** after step 2, show `AW preview`, and upload once they agree.
- **"Open my page":** `AW open`.
- **"Delete my page":** `AW delete --yes`.
- **"Show me the full report" or "What's my stack?":** open `report.html`, whose path is in the build's answer. It holds their AI-fluency profile, how they compare with published figures (each with its source) and their tech stack.
- **"Is this right?":** `AW selftest` runs the scoring engine's worked example and should report 0 failed. `report.html` explains how the type was read.

### "Sharpen my type"

The type is read from patterns. Sharpen labels a sample of about 100 of their turns with the model running this conversation, which firms up the type and the private AI-fluency score (a level and eight skill scores) that no public page shows.

```bash
AW sharpen prepare
```

Read `references/labelling.md` first. It defines the turn types, the checks and the output format. Each batch in `label_batches` gets an output file of the same name in `label_output_dir`.

- **If you can start subagents**, label the batches in parallel, one subagent per batch, all started in the same turn, with this brief: "Label the turns in `<batch path>` by following `<this skill's folder>/references/labelling.md` exactly. Write only the JSON it specifies to `<label_output_dir>/<same file name>`. Don't run other tools or open the person's files. Reply with just the number of turns labelled."
- **Otherwise**, label them yourself, one batch at a time.

Check with `AW sharpen status`: redo any batch in `missing`, and fix anything in `problems`. Then run `AW build --sharpened` and `AW upload`. Tell them the type, whether it changed, and that the firmer AI-fluency score went with it, still private.

### "Keep my full history" (Claude Code only)

Claude Code deletes transcripts after 30 days, which is why its older hours and lines are estimated or missing. The other agents keep theirs. `AW history status` shows what is already on. Each of these changes `~/.claude/settings.json`, so run only what they asked for:

- `AW history keep-transcripts --yes` sets `cleanupPeriodDays` to 36500, so transcripts stay.
- `AW history add-ledger-hook --yes` adds a SessionEnd hook that saves each session's counts, never its text, to `~/.agent-wrapped/ledger.jsonl`.

Each backs up `settings.json` first. Give the backup path.

## The types

The type is read from how they work, never graded: The Orchestrator, The Architect, The Pair Programmer, The Reviewer, The Investigator, The Delegator and The Vibe Coder. Everyone gets the nearest one, and a second when it is close. The word in front of it in the title is a habit, such as Impatient: the one of 30 numbers that is furthest from a typical developer's. If none stands out, it is the hour they prompt most, as in "The 4 PM Orchestrator", so everyone has one. An updated page keeps its habit while the numbers still support it. With `thin` history or a low `fit`, say it is the nearest match so far. Describe the work, not the person, and never present the type or the fluency profile as a verdict on their ability.
